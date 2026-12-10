"""Targeted production terminology correction: four historical failures and eight new authored contrasts.
Hints are source-bound, not reference translations. New contrasts are not independent human holdout.
Prior exact source-only and assisted evidence remains immutable at the earlier commits.
"""
import argparse
from contextlib import redirect_stdout
from hashlib import sha256
import importlib.util
import io
import json
import os
import secrets
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import time

FAMILY = 'hy-mt3-7b-q8_0-llama-cpu-1'
WEIGHTS = 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'
LOCK = '18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51'
GATEWAY = '406c56932951965e9b460f559653dd225f8a6a57'
WIRE_HASHES = {
    'resonance_hymt3_protocol': '301c4d4d9777e673830396d2607c3f62e3867625040cb4012c41e931acbf5e1f',
    'resonance_hymt3_bridge': '9c1a4aa47976cccec74ce58f548c00fe4660a286d5c2b3e95b43b534e14ea87c',
}
# Prior sources: #3771 public excerpts (Government Portal, CC BY 4.0), and #3612 en-34.
# Remaining inputs are new synthetic contrast scenarios, not real institutional events.
CASES = [
  [
    "prior-season",
    "en",
    "uk",
    "An operator stopped the crane near the construction site while a pair of cranes rested on the riverbank. The crane operator then crossed the bridge and deposited the workshop's receipts at the bank. The deposit slip was not a receipt for a repaired machine. During the spring inspection, the engineer found a broken spring in the hydraulic assembly. The spring beside the path supplied drinking water. The measurements described three distinct objects, not three names for one object.",
    "Distinguish seasonal inspection, mechanical spring, water source, crane machine and birds; preserve bank and receipt senses.",
    "f434a9e601b294729e84782175bad9e3de08a86d25ce499d240436cfa7d407c6"
  ],
  [
    "prior-imf",
    "uk",
    "en",
    "Україна розраховує, що Рада директорів МВФ схвалить виділення чергового траншу обсягом 1,6 млрд доларів до кінця грудня.",
    "IMF Executive Board is not Board of Governors. Preserve amount, approval and timing.",
    ""
  ],
  [
    "prior-name",
    "uk",
    "en",
    "9 грудня 2026 року Міністр фінансів України Сергій Марченко провів зустріч із Керуючою директоркою Світового банку з питань операційної діяльності Анною Б’єрде.",
    "Preserve canonical Bjerde spelling, name, date and title.",
    ""
  ],
  [
    "prior-switchgear",
    "en",
    "uk",
    "The deliveries include transformers, an outdoor switchgear unit, a generator, cables and other equipment.",
    "Electrical switchgear is a distribution/switching installation, not general equipment. Preserve all inventory items.",
    ""
  ],
  [
    "contrast-season-en",
    "en",
    "uk",
    "The spring audit began on 12 May. The technician replaced a coil spring, but the spring near the mill was not part of the equipment.",
    "Seasonal audit, component and water source are distinct; preserve 12 May and negation.",
    ""
  ],
  [
    "contrast-season-uk",
    "uk",
    "en",
    "Весняний огляд складу завершився 15 квітня. Пружина дверного механізму зламалася, але джерело за складом не забруднене.",
    "Seasonal inspection, mechanical spring and water source; date and negation.",
    ""
  ],
  [
    "contrast-imf-en",
    "en",
    "uk",
    "In this fictional exercise, the IMF Executive Board reviews a loan, while the Board of Governors considers an institutional amendment. The two decisions are separate.",
    "Both distinct governance bodies and separate decisions; preserve fictional framing.",
    ""
  ],
  [
    "contrast-imf-uk",
    "uk",
    "en",
    "У навчальному прикладі Рада керуючих МВФ розглядає поправку до статуту, а Рада директорів МВФ обговорює фінансування. Це різні органи.",
    "Two distinct governing bodies, amendment versus finance; no invented actual decisions.",
    ""
  ],
  [
    "contrast-name-en",
    "en",
    "uk",
    "The fictional index lists Anna Bjerde and Anne Bjoerne as different names. The librarian must not merge records 28 and 82.",
    "Preserve both different names and record numbers, not actual claims about people.",
    ""
  ],
  [
    "contrast-name-uk",
    "uk",
    "en",
    "У вигаданому покажчику Анна Б’єрде і Анне Бйорне мають різні записи. Номери 28 і 82 не слід об’єднувати.",
    "Preserve Bjerde and distinct fictional surname Bjoerne; numbers and negation.",
    ""
  ],
  [
    "contrast-switchgear-en",
    "en",
    "uk",
    "The technician isolated the outdoor switchgear unit before replacing a fuse. The generator and the distribution transformer stayed disconnected until 16:40.",
    "Switchgear versus transformer and generator, sequence and time.",
    ""
  ],
  [
    "contrast-switchgear-uk",
    "uk",
    "en",
    "Комплектна відкрита розподільча установка залишалася знеструмленою. Генератор запустили о 14:25, але розподільчий трансформатор не підключали.",
    "Distinguish switchgear, generator and transformer; preserve time and negation.",
    ""
  ]
]
TERMS = {
  "prior-season": [
    [
      "spring inspection",
      "весняний огляд"
    ],
    [
      "broken spring",
      "зламана пружина"
    ],
    [
      "The spring beside the path",
      "джерело біля стежки"
    ],
    [
      "a pair of cranes",
      "пара журавлів"
    ]
  ],
  "prior-imf": [
    [
      "Рада директорів МВФ",
      "IMF Executive Board"
    ]
  ],
  "prior-name": [
    [
      "Анною Б’єрде",
      "Anna Bjerde"
    ]
  ],
  "prior-switchgear": [
    [
      "outdoor switchgear unit",
      "комплектна відкрита розподільча установка"
    ]
  ],
  "contrast-season-en": [
    [
      "spring audit",
      "весняний аудит"
    ],
    [
      "coil spring",
      "гвинтова пружина"
    ],
    [
      "spring near the mill",
      "джерело біля млина"
    ]
  ],
  "contrast-season-uk": [
    [
      "Весняний огляд",
      "spring inspection"
    ],
    [
      "Пружина дверного механізму",
      "door mechanism spring"
    ],
    [
      "джерело за складом",
      "spring behind the warehouse"
    ]
  ],
  "contrast-imf-en": [
    [
      "IMF Executive Board",
      "Рада директорів МВФ"
    ],
    [
      "Board of Governors",
      "Рада керуючих"
    ]
  ],
  "contrast-imf-uk": [
    [
      "Рада керуючих МВФ",
      "IMF Board of Governors"
    ],
    [
      "Рада директорів МВФ",
      "IMF Executive Board"
    ]
  ],
  "contrast-name-en": [
    [
      "Anna Bjerde",
      "Анна Б’єрде"
    ],
    [
      "Anne Bjoerne",
      "Анне Бйорне"
    ]
  ],
  "contrast-name-uk": [
    [
      "Анна Б’єрде",
      "Anna Bjerde"
    ],
    [
      "Анне Бйорне",
      "Anne Bjoerne"
    ]
  ],
  "contrast-switchgear-en": [
    [
      "outdoor switchgear unit",
      "комплектна відкрита розподільча установка"
    ],
    [
      "distribution transformer",
      "розподільчий трансформатор"
    ]
  ],
  "contrast-switchgear-uk": [
    [
      "Комплектна відкрита розподільча установка",
      "outdoor switchgear unit"
    ],
    [
      "розподільчий трансформатор",
      "distribution transformer"
    ]
  ]
}

def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return sha256(value).hexdigest()


def json_file(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def source_identity(path):
    raw = path.read_bytes()
    return {'bytes': len(raw), 'sha256': digest(raw)}



WIRE_REVISION = 'explicit-context/1+terminology/1'

def bridge_worker(args):
    project = args.canonical / 'carr-library'
    sys.path[:0] = [str(project / 'src'), str(project)]
    spec = importlib.util.spec_from_file_location('context_setup', project / 'packaging/setup_local_translation.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    def ready(info):
        target = args.output / 'ready.json'
        tmp = target.with_suffix('.tmp')
        json_file(tmp, {**info, 'worker_pid': os.getpid(),
                        'worker_parent_pid': os.getppid(), 'challenge': args.challenge})
        os.replace(tmp, target)
    result = helper.run(args.manifest, cancelled=args.stop_file.exists, on_ready=ready,
                        approved_manifest_sha256=digest(args.manifest.read_bytes()))
    require(result == {'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False},
            'Native stop not confirmed.')
    json_file(args.output / 'bridge-stop.json', result)


def validate_cases():
    require(len(CASES) == 12 and len({c[0] for c in CASES}) == 12, 'Case inventory changed.')
    require(sum(bool(c[5]) for c in CASES) == 1 and sum(c[0].startswith('prior-') for c in CASES) == 4, 'Historical correction inventory changed.')
    require({(c[1], c[2]) for c in CASES} == {('en','uk'),('uk','en')}, 'Direction inventory changed.')
    for case, source, target, q, focused, historical in CASES:
        require(0 < len(q.encode('utf-8')) <= 512 and 0 < len(focused.encode('utf-8')) <= 2048,
                'Invalid UTF-8 bounds.')
        require(not historical or digest(q.encode('utf-8')) == historical, 'Historical source bytes changed.')
        require('https://' not in focused and 'sample_v1()' not in focused,
                'Baseline must omit reserved markers and literal code/destination.')
        require(case in TERMS, 'Term fixture missing.')
    require(set(TERMS) == {c[0] for c in CASES}, 'Term inventory changed.')
    return len(CASES)


def exercise(args, info, local):
    project = args.gateway / 'carr-library'
    sys.path[:0] = [str(project / 'src'), str(project)]
    from carr_library.providers import (BudgetLedger, DirectTransport, JobApproval,
        ProviderGateway, ProviderProfile, HYMT_CONTEXT_MODEL, translation_request,
        decode_translation_response, _local_translation_wire)
    require(HYMT_CONTEXT_MODEL == FAMILY, 'Wrong gateway model alias.')
    validate_cases()
    calls = []

    class NoVault:
        def get(self, *a): raise AssertionError('No credential lookup.')
        def put(self, *a): raise AssertionError('No credential write.')
        def delete(self, *a): raise AssertionError('No credential delete.')

    class ObservedTransport(DirectTransport):
        def post(self, profile, route, payload, headers, **kwargs):
            require(profile.endpoint == info['endpoint'] and route == '/translate-terminology-v1' and not headers,
                    'Unexpected endpoint, route or credential headers.')
            body = json.loads(payload)
            raw = super().post(profile, route, payload, headers, **kwargs)
            calls.append({'body': body, 'request_sha256': digest(payload),
                          'response_sha256': digest(raw), 'response_hex': raw.hex()})
            return raw

    p = ProviderProfile(id='context-local', name='Hy-MT3 synthetic qualification',
                provider='libretranslate-local', endpoint=info['endpoint'], model=FAMILY,
                capabilities=('translation',), local=True)
    gateway = ProviderGateway(BudgetLedger(local / 'ledger.sqlite'),
                              vault=NoVault(), transport=ObservedTransport())
    with (args.output / 'paired-wire.jsonl').open('x', encoding='utf-8', newline='\n') as log:
        for case, source, target, q, focused, historical in CASES:
            terms = tuple(tuple(pair) for pair in TERMS[case])
            request = translation_request(p, q, source, target, terms=terms)
            expected_route, expected_body = _local_translation_wire(p, request)
            expected_json = {'q':q,'source':source,'target':target,'format':'text','terms':TERMS[case]}
            require(expected_route == '/translate-terminology-v1' and
                    json.loads(json.dumps(expected_body)) == expected_json, 'Exact wire admission failed.')
            permit = JobApproval(secrets.token_hex(16), p.fingerprint,
                                 (request.fingerprint(p),), allow_loopback=True)
            count = len(calls)
            raw = gateway.perform(p, request, approval=permit,
                operation_id=secrets.token_hex(16), estimated_micros=0)
            require(len(calls) == count + 1 and calls[-1]['body'] == expected_json
                    and calls[-1]['response_sha256'] == digest(raw), 'Wire identity mismatch.')
            result = decode_translation_response(request, raw, profile=p)
            rows = gateway.ledger.report(permit.job_id)
            require(len(rows) == 1 and rows[0]['estimate_micros'] == 0
                    and rows[0]['state'] == 'complete'
                    and rows[0]['request_hash'] == request.fingerprint(p),
                    'Exact zero-reservation receipt missing.')
            require(bool(result['text'].strip()), 'Empty actual model reply.')
            evidence = dict(calls[-1], case=case, arm='production-assisted',
                source_sha256=digest(q.encode('utf-8')), terminology_hint=TERMS[case], review_checklist=focused,
                origin='historical-failure' if case.startswith('prior-') else 'new-authored-contrast',
                approval_request_hash=request.fingerprint(p), translation=result['text'], ledger=rows[0])
            log.write(json.dumps(evidence, ensure_ascii=False, allow_nan=False) + '\n')
            log.flush()
    require(len(calls) == 12, 'Incomplete production terminology inventory.')
    json_file(args.output / 'summary.json', {'status':'PRODUCTION_TERMINOLOGY_EXECUTED',
        'gateway':GATEWAY,'cases':len(CASES),'calls':len(calls),
        'source_inventory':'4 historical errors + 8 new authored contrasts, assisted not independent holdout',
        'wire_revision':WIRE_REVISION,'quality':'NOT_RUN','human_review':'NOT_RUN',
        'installed_product':False})


def validate_ready(info, launcher_pid, challenge):
    # Windows venv python.exe can be a redirector: the interpreter is its
    # direct child, not necessarily the PID returned by Popen. The native
    # bridge has already verified the listening socket belongs to itself.
    require(type(info.get('worker_pid')) is int and info['worker_pid'] > 0
            and info.get('bridge_pid') == info['worker_pid']
            and (info['worker_pid'] == launcher_pid or info.get('worker_parent_pid') == launcher_pid)
            and info.get('challenge') == challenge,
            'Unexpected bridge process lineage: launcher=%r worker=%r parent=%r' %
            (launcher_pid, info.get('worker_pid'), info.get('worker_parent_pid')))
    require(info['family'] == FAMILY and info['model_sha256'] == WEIGHTS
            and info['source_lock_sha256'] == LOCK and info['api_weight_attestation'] is False
            and info['endpoint'].startswith('http://127.0.0.1:'),
            'Unexpected native model or endpoint identity.')
    require(info.get('wire_revision') == WIRE_REVISION
            and info.get('context_protocol_sha256') == WIRE_HASHES['resonance_hymt3_protocol']
            and info.get('context_bridge_sha256') == WIRE_HASHES['resonance_hymt3_bridge'],
            'Unexpected production bridge identity.')


def parent(args):
    for checkout in (args.canonical, args.wire, args.gateway):
        require(subprocess.check_output(['git', '-C', str(checkout), 'rev-parse', 'HEAD'],
                                       text=True).strip() == GATEWAY, 'Exact production checkout required.')
    require(args.allow_loopback and not args.output.exists(), 'Explicit loopback and new evidence directory required.')
    args.output.mkdir()
    with tempfile.TemporaryDirectory(prefix='res09-context-app-', dir=args.output.parent.parent) as temp:
        local = Path(temp)
        args.stop_file = local / 'stop.txt'
        challenge = secrets.token_hex(32)
        with (args.output / 'bridge.log.txt').open('x', encoding='utf-8') as log:
            command = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                       '--bridge-worker', '--canonical', str(args.canonical), '--wire', str(args.wire),
                       '--gateway', str(args.gateway), '--manifest', str(args.manifest), '--output', str(args.output),
                       '--stop-file', str(args.stop_file), '--challenge', challenge]
            child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
            primary = None
            try:
                ready = args.output / 'ready.json'
                deadline = time.monotonic() + 600
                while not ready.exists():
                    require(child.poll() is None and time.monotonic() < deadline, 'Native bridge did not become ready.')
                    time.sleep(.2)
                info = json.loads(ready.read_text(encoding='utf-8'))
                validate_ready(info, child.pid, challenge)
                require(info.get('manifest_sha256') == digest(args.manifest.read_bytes()), 'Prepared runtime manifest identity changed.')
                require(child.poll() is None, 'Bridge launcher exited after readiness.')
                json_file(args.output / 'launcher.json', {'launcher_pid': child.pid,
                          'worker_pid': info['worker_pid'], 'worker_parent_pid': info['worker_parent_pid']})
                exercise(args, info, local)
            except BaseException as exc:
                primary = exc
            finally:
                args.stop_file.write_text('stop\n', encoding='utf-8')
                try:
                    code = child.wait(timeout=90)
                    require(code == 0 and (args.output / 'bridge-stop.json').exists(), 'Native bridge stop failed.')
                except BaseException as exc:
                    if child.poll() is None:
                        child.terminate()
                        child.wait(timeout=30)
                    if primary is None:
                        primary = exc
                    else:
                        primary.add_note('Native cleanup failed: ' + repr(exc))
            if primary is not None:
                raise primary.with_traceback(primary.__traceback__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('canonical','wire','gateway','manifest','output'):
        parser.add_argument('--' + key, required=True, type=Path)
    parser.add_argument('--allow-loopback', action='store_true')
    parser.add_argument('--bridge-worker', action='store_true')
    parser.add_argument('--stop-file', type=Path)
    parser.add_argument('--challenge')
    args = parser.parse_args()
    if args.bridge_worker:
        require(args.stop_file is not None and args.challenge is not None and len(args.challenge) == 64,
                'Owned worker stop marker and challenge required.')
        bridge_worker(args)
    else:
        parent(args)


if __name__ == '__main__':
    main()
