"""Post-release public bilingual text diagnostic. Source-only production wire.
Externally published references retained for review, never sent to the model.
Not a balanced acceptance corpus or human linguistic assessment.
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
# Government Portal of Ukraine, CC BY 4.0 unless otherwise stated.
# Exact short parallel excerpts published 8–9 December 2026.
# Publication dates do not prove training exclusion or human translation.
PAIRS = [
  [
    "world-bank",
    "2026-12-09",
    "do-kintsia-roku-ukrainy-otrymaie-shche-ponad-37-mlrd-dolariv-ssha-biudzhetnoi-pidtrymky-vid-donoriv-cherez-proiekty-svitovoho-banku",
    "On December 9, 2026, Minister of Finance of Ukraine Sergii Marchenko held a meeting with World Bank Managing Director of Operations Anna Bjerde.",
    "9 грудня 2026 року Міністр фінансів України Сергій Марченко провів зустріч із Керуючою директоркою Світового банку з питань операційної діяльності Анною Б’єрде."
  ],
  [
    "imf",
    "2026-12-08",
    "ukraina-rozrakhovuie-na-skhvalennia-radoiu-dyrektoriv-mvf-transhu-obsiahom-16-mlrd-dolariv-do-kintsia-hrudnia-serhii-koretskyi",
    "Ukraine expects the IMF Executive Board to approve the next disbursement of USD 1.6 billion by the end of December.",
    "Україна розраховує, що Рада директорів МВФ схвалить виділення чергового траншу обсягом 1,6 млрд доларів до кінця грудня."
  ],
  [
    "energy",
    "2026-12-08",
    "ukrainski-rehiony-cherez-fond-pidtrymky-enerhetyky-mynuloho-tyzhnia-otrymaly-obladnannia-na-ponad-51-mln-ievro",
    "The deliveries include transformers, an outdoor switchgear unit, a generator, cables and other equipment.",
    "Йдеться про трансформатори, комплектну відкриту розподільчу установку, генератор, кабелі та інше устаткування."
  ],
  [
    "housing",
    "2026-12-09",
    "uriad-spriamuvav-zekonomleni-koshty-na-vidnovlennia-shche-trokh-zhytlovykh-budynkiv-u-zaporizhzhi",
    "In total, the program provides for the restoration of 14 apartment buildings and one healthcare facility in Zaporizhzhia.",
    "Загалом за цією програмою в Запоріжжі заплановано відновити 14 житлових будинків і один медичний заклад."
  ],
  [
    "education",
    "2026-12-08",
    "serhii-koretskyi-uriad-spriamovuie-5015-mln-hrn-na-vyplaty-zarplat-uchyteliam-do-kintsia-roku",
    "Additional funding will go to 124 communities across 22 regions.",
    "Додаткове фінансування отримають 124 громади у 22 областях."
  ],
  [
    "civil-service",
    "2026-12-09",
    "serhii-koretskyi-uriad-vidnovliuie-konkursni-vidbory-na-posady-kerivnykiv-tsovv",
    "According to him, the competitions will cover both vacant positions and those currently held by acting heads.",
    "За його словами, конкурси стосуватимуться як вакантних посад, так і тих, де є виконувачі обов’язків."
  ],
  [
    "unity-network",
    "2026-12-08",
    "do-merezhi-iednosti-ukraintsiv-doluchylysia-pershi-orhanizatsii-minsotspolityky",
    "The Ministry of Social Policy, Family and Unity coordinates the Network, and the National Unity Agency is its operator.",
    "Діяльність Мережі єдності координує Мінсоцполітики, а оператором є державне ТОВ «Агенція національної єдності»."
  ]
]
CASES = []
for key, date, slug, en, uk in PAIRS:
    en_url = 'https://www.kmu.gov.ua/en/news/' + slug
    uk_url = 'https://www.kmu.gov.ua/news/' + slug
    CASES.extend([(key+'-en-uk', 'en', 'uk', en, uk, en_url, uk_url, date),
                  (key+'-uk-en', 'uk', 'en', uk, en, uk_url, en_url, date)])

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
    require(len(PAIRS) == 7 and len(CASES) == 14 and len({c[0] for c in CASES}) == 14,
            'Case inventory changed.')
    require(len({c[3] for c in CASES}) == 14, 'Duplicate input.')
    require(sum(c[1] == 'en' and c[2] == 'uk' for c in CASES) == 7 and
            sum(c[1] == 'uk' and c[2] == 'en' for c in CASES) == 7, 'Directions changed.')
    for case, source, target, q, reference, source_url, reference_url, date in CASES:
        require(date in ('2026-12-08', '2026-12-09'), 'Publication date changed.')
        require(0 < len(q.encode('utf-8')) <= 512 and 0 < len(reference.encode('utf-8')) <= 512,
                'Invalid UTF-8 bounds.')
        require(source_url.startswith('https://www.kmu.gov.ua/') and
                reference_url.startswith('https://www.kmu.gov.ua/'), 'Attribution missing.')
        require(q != reference and source_url != reference_url, 'Invalid paired excerpt.')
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
            require(profile.endpoint == info['endpoint'] and route == '/translate' and not headers,
                    'Unexpected endpoint, route or credential headers.')
            body = json.loads(payload)
            raw = super().post(profile, route, payload, headers, **kwargs)
            calls.append({'body': body, 'request_sha256': digest(payload),
                          'response_sha256': digest(raw), 'response_hex': raw.hex()})
            return raw

    p = ProviderProfile(id='context-local', name='Hy-MT3 post-release public text qualification',
                provider='libretranslate-local', endpoint=info['endpoint'], model=FAMILY,
                capabilities=('translation',), local=True)
    gateway = ProviderGateway(BudgetLedger(local / 'ledger.sqlite'),
                              vault=NoVault(), transport=ObservedTransport())
    with (args.output / 'paired-wire.jsonl').open('x', encoding='utf-8', newline='\n') as log:
        for case, source, target, q, reference, source_url, reference_url, date in CASES:
            request = translation_request(p, q, source, target)
            expected_route, expected_body = _local_translation_wire(p, request)
            expected_json = {'q':q,'source':source,'target':target,'format':'text'}
            require(expected_route == '/translate' and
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
            evidence = dict(calls[-1], case=case, arm='production-unassisted',
                source_sha256=digest(q.encode('utf-8')), reference_sha256=digest(reference.encode('utf-8')),
                source_url=source_url, reference_url=reference_url, publication_date=date,
                reference=reference,
                approval_request_hash=request.fingerprint(p), translation=result['text'], ledger=rows[0])
            log.write(json.dumps(evidence, ensure_ascii=False, allow_nan=False) + '\n')
            log.flush()
    require(len(calls) == 14, 'Incomplete post-release public text inventory.')
    json_file(args.output / 'summary.json', {'status':'PRODUCTION_UNASSISTED_EXECUTED',
        'gateway':GATEWAY,'cases':len(CASES),'calls':len(calls),
        'source_inventory':'7 externally published short parallel excerpts, both directions; not balanced or verified human translation',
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
