"""Invoke the unchanged selected owner validators on retained original inputs.

This local receiving driver performs no fetch, download, rebuild or activation.
It cannot manufacture producer outcomes; metadata must report terminal success.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path('/workspace/scratch/40ce2d5a1198')
AREA = ROOT / 'owner-7acd-originals'
HELPER = ROOT / 'nvda-loopback-consumer-preparation/control/.github/scripts/admit_owner_nvda_wheel.py'
HELPER_SHA = 'c91f4d1503c66dc3f80dec128a2a758e6a9be19c24a88b6e4e2199d613779ec1'
FREEZE = ROOT / 'nvda-owner-7acd-freeze/source-expectations.json'
FREEZE_SHA = 'd454ced18a2d6aad3bccb8f24d55c284112cdd030d9be56f7dd29bdae324c607'
PROFILE_SHA = '6e6bdf335763857a10b86fd3d6658aaad7b6a85e25b321d81a6042161b458934'
OWNER = '7acd8a97b8ca0a0e3fc51ca42e3be1c02c9eec6e'
PROJECT = Path('/home/resonance-owner-depth20-named-20261205/actual-depth20-checkout/carr-library')


def pinned(path, checksum):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != checksum:
        raise RuntimeError('Pinned receiving input changed: ' + str(path))
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('metadata', 'inputs'))
    parser.add_argument('--download', type=Path)
    parser.add_argument('--inputs', type=Path)
    args = parser.parse_args()
    namespace = {'__name__': 'selected_owner_validator', '__file__': str(HELPER)}
    exec(compile(pinned(HELPER, HELPER_SHA), str(HELPER), 'exec'), namespace)
    freeze = json.loads(pinned(FREEZE, FREEZE_SHA))
    profile = json.loads(pinned(AREA / 'producer-identity.json', PROFILE_SHA))
    namespace['SOURCE_EXPECTATIONS'] = freeze['expectations']
    # Validate fixed route keys against the original template before binding.
    namespace['binding'](profile)
    namespace['PROFILE'] = profile
    require = namespace['require']
    require(profile['source_commit'] == OWNER, 'Unexpected owner source.')
    api_path = AREA / 'api-admission.json'
    if args.stage == 'metadata':
        names = ('owner-producer-run.json', 'owner-producer-attempt-jobs.json',
                 'owner-producer-artifacts.json')
        originals = {name: namespace['read'](AREA / name, 2 * namespace['MIB']) for name in names}
        run, jobs, artifacts = (namespace['decoded'](originals[name]) for name in names)
        owner = namespace['admit_run'](run, jobs, profile)
        artifact = namespace['admit_artifact'](artifacts, profile)
        result = {'schema': 1, 'status': 'EXACT_SUCCESSFUL_OWNER_PRODUCER',
                  'binding': profile, 'owner_job': owner, 'artifact': artifact,
                  'original_api_metadata': {name: namespace['identity'](raw)
                                            for name, raw in originals.items()}}
        namespace['write_new'](api_path, result)
    else:
        require(args.download is not None and args.inputs is not None, 'Original download and fresh input paths are required.')
        admission = namespace['decoded'](namespace['read'](api_path, 2 * namespace['MIB']))
        head = subprocess.check_output(['git', '-C', str(PROJECT.parent), 'rev-parse', 'HEAD'], text=True).strip()
        require(head == OWNER, 'Wheel comparison checkout differs from the original owner.')
        require(subprocess.run(['git', '-C', str(PROJECT.parent), 'diff', '--quiet', 'HEAD', '--'], check=False).returncode == 0,
                'Tracked owner comparison bytes have changed.')
        retained = namespace['extract_inputs'](args.download, args.inputs, admission, profile)
        namespace['write_new'](AREA / 'extracted-original-inputs.json', retained)
        result = namespace['verify_owner_wheel'](args.inputs, PROJECT)
        namespace['write_new'](AREA / 'original-wheel-and-inputs-admission.json', result)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
