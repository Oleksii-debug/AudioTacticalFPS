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
HELPER = ROOT / 'nvda-loopback-consumer-preparation/control/.github/scripts/admit_owner_nvda_wheel.py'
HELPER_SHA = 'c91f4d1503c66dc3f80dec128a2a758e6a9be19c24a88b6e4e2199d613779ec1'
WITHDRAWN_OWNERS = frozenset({'8da96214219e1639fd8917bb4fbf5cd3923322aa'})
HELD_OWNERS = frozenset({'c36269a6d02db726fda0b03150ab6b9961c232fd', '8580ef4f88265cb3aacd7cfb6c2384ef59adc15b'})


def pinned(path, checksum):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != checksum:
        raise RuntimeError('Pinned receiving input changed: ' + str(path))
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('metadata', 'inputs'))
    parser.add_argument('--area', required=True, type=Path)
    parser.add_argument('--freeze', required=True, type=Path)
    parser.add_argument('--freeze-sha256', required=True)
    parser.add_argument('--profile', required=True, type=Path)
    parser.add_argument('--profile-sha256', required=True)
    parser.add_argument('--owner', required=True)
    parser.add_argument('--project', type=Path,
                        help='Exact actual owner checkout carr-library directory; required for inputs')
    parser.add_argument('--download', type=Path)
    parser.add_argument('--inputs', type=Path)
    args = parser.parse_args()
    if args.owner in WITHDRAWN_OWNERS:
        parser.error('This exact owner was withdrawn from delivery and cannot be admitted.')
    if args.owner in HELD_OWNERS:
        parser.error('This exact owner is on HOLD and is inadmissible for final delivery pending the elected successor.')
    namespace = {'__name__': 'selected_owner_validator', '__file__': str(HELPER)}
    exec(compile(pinned(HELPER, HELPER_SHA), str(HELPER), 'exec'), namespace)
    freeze = json.loads(pinned(args.freeze, args.freeze_sha256))
    profile = json.loads(pinned(args.profile, args.profile_sha256))
    namespace['SOURCE_EXPECTATIONS'] = freeze['expectations']
    # Validate fixed route keys against the original template before binding.
    namespace['binding'](profile)
    namespace['PROFILE'] = profile
    require = namespace['require']
    require(profile['source_commit'] == args.owner, 'Unexpected owner source.')
    require(freeze.get('schema') == 'resonance.source-owned-consumer-expectations/1'
            and freeze.get('status') == 'SOURCE_EXPECTATIONS_FROZEN_PRODUCER_IDS_UNBOUND'
            and freeze.get('owner_success_receipts_used') is False
            and all(freeze.get(name) is None for name in ('run_id', 'run_attempt', 'workflow_id', 'job_id'))
            and freeze.get('owner', {}).get('commit') == args.owner
            and freeze.get('owner', {}).get('tree') == profile['source_tree'],
            'An independently reviewed producer-unbound freeze for this exact owner is required.')
    namespace['source_expectations'](profile)
    require(namespace['expectations_digest'](freeze['expectations']) == freeze.get('expectations_sha256'),
            'The independently frozen expectation digest differs.')
    api_path = args.area / 'api-admission.json'
    if args.stage == 'metadata':
        names = ('owner-producer-run.json', 'owner-producer-attempt-jobs.json',
                 'owner-producer-artifacts.json')
        originals = {name: namespace['read'](args.area / name, 2 * namespace['MIB']) for name in names}
        run, jobs, artifacts = (namespace['decoded'](originals[name]) for name in names)
        owner = namespace['admit_run'](run, jobs, profile)
        artifact = namespace['admit_artifact'](artifacts, profile)
        result = {'schema': 1, 'status': 'EXACT_SUCCESSFUL_OWNER_PRODUCER',
                  'binding': profile, 'owner_job': owner, 'artifact': artifact,
                  'original_api_metadata': {name: namespace['identity'](raw)
                                            for name, raw in originals.items()}}
        namespace['write_new'](api_path, result)
    else:
        require(args.download is not None and args.inputs is not None and args.project is not None,
                'Original download, fresh input paths and the exact owner project checkout are required.')
        admission = namespace['decoded'](namespace['read'](api_path, 2 * namespace['MIB']))
        head = subprocess.check_output(['git', '-C', str(args.project.parent), 'rev-parse', 'HEAD'], text=True).strip()
        require(head == args.owner, 'Wheel comparison checkout differs from the original owner.')
        require(subprocess.run(['git', '-C', str(args.project.parent), 'diff', '--quiet', 'HEAD', '--'], check=False).returncode == 0,
                'Tracked owner comparison bytes have changed.')
        retained = namespace['extract_inputs'](args.download, args.inputs, admission, profile)
        namespace['write_new'](args.area / 'extracted-original-inputs.json', retained)
        result = namespace['verify_owner_wheel'](args.inputs, args.project)
        namespace['write_new'](args.area / 'original-wheel-and-inputs-admission.json', result)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
