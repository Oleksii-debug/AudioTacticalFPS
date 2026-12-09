"""Exact receiver: integrated CLI, durable /11 jobs and native Hy-MT3 runtime.

Isolated experimental terminology instruction; not the production bridge protocol.
Historical focused arms are reused from #3581; fresh contrast arms are newly executed.
No private text, target-sentence references, output rewriting or quality claim.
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
GATEWAY = '5c5e8d0d9b4227ea77c395d55e2741ccd22704c5'
CLI_BLOB = '85bbee32df13deb643d7309f711397daffae143d'
WIRE_HASHES = {
    'resonance_hymt3_protocol': 'cb1f439798aca2527d5eda00fc557a879c746fda4b3605f3888864b1d85fd54c',
    'resonance_hymt3_bridge': 'aa147082177b65af131eef4402b506dff9d94612441b6191cf58fc636c660784',
}
# Historical source hashes independently recovered from #3411 artifact 16206259854.
# Previous focused outputs: #3581 run 48261016859. Terms are explicit hints, not independent quality references.
CASES = [
  [
    "en-02",
    "en",
    "uk",
    "On 24 November 2026, Olena Marchenko and Mykola Kovalenko met the engineer at the east entrance. The spring that held the pressure plate had fractured during the spring inspection, but no one had yet established whether the fracture began before the inspection. A spare spring was kept in a sealed envelope marked",
    "Field report: a workshop and a public archive. Inspection. The engineer did not replace the original component until its photograph and measurement had been recorded. The measured length was 1.25 metres, not 12.5 metres.",
    "4bf0d76278229f994a3c00233b6f21273c8db31e0a7978f7e5e3f818144d8608"
  ],
  [
    "en-34",
    "en",
    "uk",
    "An operator stopped the crane near the construction site while a pair of cranes rested on the riverbank. The crane operator then crossed the bridge and deposited the workshop's receipts at the bank. The deposit slip was not a receipt for a repaired machine. During the spring inspection, the engineer found a broken spring in the hydraulic assembly. The spring beside the path supplied drinking water. The measurements described three distinct objects, not three names for one object.",
    "Two cranes and a bank. Machinery and water. A natural spring fed the stream below the old bridge. The report distinguishes the source of the water from the mechanical spring and from the season.",
    "f434a9e601b294729e84782175bad9e3de08a86d25ce499d240436cfa7d407c6"
  ],
  [
    "en-36",
    "en",
    "uk",
    "The editor retained the original report with the heading, date and author. The published edition could correct a typing mistake in an explanatory paragraph but could not silently alter an exact quotation. Mykola Kovalenko signed the change log on 26 November 2026. Of 18 entries, 13 were confirmed and five remained unresolved. The editor did not infer that the five entries were false. The revised explanation and its source must be available separately after restart.",
    "Publication record. The first edition of the report is read-only. The revised edition may correct an obvious spelling mistake without changing a quotation attributed to an earlier source.",
    "7d6d4e2327a98f68d71656f6b527802e582366f6b68289078313139fd3811888"
  ],
  [
    "uk-31",
    "uk",
    "en",
    "Підпис у журналі видачі не є підтвердженням приймання другої дози. Перевіряльник зіставив записи, не змінюючи оригіналів.",
    "Два журнали в аптеці. Олена отримала дві запечатані дози о 08:15. Першу дозу вона прийняла о 09:00, а другу повернула нерозкритою об 11:30.",
    "4717cef17316fb64629e74f40b3e72ea08426041ea874ac3ec4c030ba0b8d287"
  ],
  [
    "uk-48",
    "uk",
    "en",
    "вона позначала конверт. Збережіть",
    "Точні позначки й посилання. Наступний запис мав позначку. Секретар прочитав позначку.",
    "fac38b07b3b7b7842c394ff9170faba65b0cf5136546fddc2461218d59bd5f40"
  ],
  [
    "fresh-en-lease",
    "en",
    "uk",
    "The lease was signed by Iryna Melnyk on 2 March 2026. The tenant paid 340 euros, not 430, and the owner did not retain the key.",
    "A record of a property rental and the handover of keys.",
    ""
  ],
  [
    "fresh-uk-seal",
    "uk",
    "en",
    "Архіваріус оглянув сургучну печатку на листі від 14 квітня. Він не відкривав листа і записав номер 73.",
    "Архівний опис старого листа та стану його запечатування.",
    ""
  ],
  [
    "fresh-en-birds",
    "en",
    "uk",
    "Three sandhill cranes flew over the wetland at dawn. The operator recorded 17 calls but reported no injured birds.",
    "A naturalist's report from a wetland during migration.",
    ""
  ],
  [
    "fresh-uk-bank",
    "uk",
    "en",
    "На крутому березі річки Олена знайшла дві монети. Вона не передала їх до банку до 18:00.",
    "Польові спостереження біля річки та подальша поїздка до фінансової установи.",
    ""
  ],
  [
    "fresh-en-dosing",
    "en",
    "uk",
    "The nurse recorded drug administration at 07:40. The second sealed packet was returned unused, although its delivery had been recorded.",
    "Two separate hospital records: handover of a packet and actual use of medicine.",
    ""
  ],
  [
    "fresh-uk-castle",
    "uk",
    "en",
    "Середньовічний замок стоїть на пагорбі, але дверний замок на північній брамі замінили лише у 2025 році.",
    "Архітектурний опис фортеці та ремонт механізму дверей.",
    ""
  ],
  [
    "fresh-en-archive",
    "en",
    "uk",
    "The archivist added a cross-reference to the catalogue on 6 May. She retained the original quotation and did not correct the quoted date.",
    "Library catalogue maintenance, with a quotation preserved as evidence.",
    ""
  ]
]
TERMS = {
  "en-02": [
    [
      "spring inspection",
      "весняний огляд"
    ]
  ],
  "en-34": [
    [
      "a pair of cranes",
      "пара журавлів"
    ],
    [
      "The spring beside the path",
      "джерело біля стежки"
    ]
  ],
  "en-36": [
    [
      "silently alter",
      "непомітно змінювати"
    ]
  ],
  "uk-31": [
    [
      "приймання другої дози",
      "taking the second dose"
    ]
  ],
  "uk-48": [
    [
      "вона",
      "it"
    ]
  ],
  "fresh-en-lease": [
    [
      "lease",
      "договір оренди"
    ]
  ],
  "fresh-uk-seal": [
    [
      "сургучну печатку",
      "wax seal"
    ]
  ],
  "fresh-en-birds": [
    [
      "sandhill cranes",
      "канадські журавлі"
    ]
  ],
  "fresh-uk-bank": [
    [
      "березі річки",
      "riverbank"
    ]
  ],
  "fresh-en-dosing": [
    [
      "drug administration",
      "введення лікарського засобу"
    ]
  ],
  "fresh-uk-castle": [
    [
      "Середньовічний замок",
      "medieval castle"
    ],
    [
      "дверний замок",
      "door lock"
    ]
  ],
  "fresh-en-archive": [
    [
      "cross-reference",
      "перехресне посилання"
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



MARKER = 'RES09_TERMINOLOGY_V1\n'
TERMINOLOGY_NOTICE = 'https://huggingface.co/tencent/Hy-MT3-7B/blob/main/README.md'
WIRE_REVISION = 'diagnostic-terminology/1'

def terminology_background(q, pairs):
    require(type(pairs) is list and 1 <= len(pairs) <= 8, 'Invalid term count.')
    seen = set()
    for pair in pairs:
        require(type(pair) is list and len(pair) == 2, 'Invalid term pair.')
        source, target = pair
        for term in pair:
            require(type(term) is str and 0 < len(term.encode('utf-8')) <= 160
                    and term == term.strip() and all(ord(c) >= 32 for c in term)
                    and all(m not in term for m in ('[Background Information]', '[Source Text]', '<|', ' translates to ')),
                    'Invalid explicit term text.')
        require(source in q and len(source) < len(q) // 2 and source not in seen,
                'Term must be unique and source-proven, not a complete reference.')
        seen.add(source)
    result = MARKER + json.dumps(pairs, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    require(len(result.encode('utf-8')) <= 2048, 'Term allowance exceeded.')
    return result


class ExperimentalProtocol:
    """Diagnostic-only proxy. Preserve the native generation/validation settings."""
    def __init__(self, base):
        self.base = base

    def __getattr__(self, name):
        return getattr(self.base, name)

    def context_user_prompt(self, source, direction, background):
        ordinary = self.base.context_user_prompt(source, direction, background)
        if not background.startswith(MARKER):
            return ordinary
        pairs = self.base.strict_json(background[len(MARKER):].encode('utf-8'), maximum=2048)
        require(terminology_background(source, pairs) == background, 'Noncanonical terminology background.')
        target = 'Ukrainian' if direction == 'en-uk' else 'English'
        return ('Reference the following translations:\n'
                + '\n'.join(a + ' translates to ' + b for a, b in pairs)
                + '\n\nTranslate the following text into ' + target
                + '. Note that you must ONLY output the translated result without any additional explanation:\n\n'
                + source)

    def context_template_request(self, source, direction, background):
        return {'messages': [{'role': 'user', 'content': self.context_user_prompt(source, direction, background)}],
                'add_generation_prompt': True}

    def rendered_context_prompt(self, value, source, direction, background):
        require(type(value) is dict and set(value) == {'prompt'}, 'Invalid template response.')
        prompt = value['prompt']
        message = self.context_user_prompt(source, direction, background)
        require(type(prompt) is str and 0 < len(prompt.encode('utf-8')) <= self.base.MAX_TEXT
                and prompt.count(message) == 1, 'Native template failed exact terminology message retention.')
        return prompt


def experimental_identity():
    return digest(Path(__file__).read_bytes())


def bridge_worker(args):
    # Isolate canonical setup dependencies from the gateway's app source.
    project = args.canonical / 'carr-library'
    sys.path[:0] = [str(project / 'src'), str(project)]
    spec = importlib.util.spec_from_file_location('context_setup', project / 'packaging/setup_local_translation.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    helper._windows()
    def ready(info):
        target = args.output / 'ready.json'
        tmp = target.with_suffix('.tmp')
        json_file(tmp, {**info, 'worker_pid': os.getpid(),
                        'worker_parent_pid': os.getppid(), 'challenge': args.challenge})
        os.replace(tmp, target)
    # Reuse complete verified runtime and owned bridge, but never attest
    # the experimental prompt as the qualified production wire.
    lock, _, _ = helper.inputs()
    helper._qualified(lock)
    context = helper.context_inputs()
    base = helper._protocol(context)
    bridge = helper._module('resonance_hymt3_bridge', context['resonance_hymt3_bridge.py'])
    require(digest(context['resonance_hymt3_protocol.py']) == WIRE_HASHES['resonance_hymt3_protocol']
            and digest(context['resonance_hymt3_bridge.py']) == WIRE_HASHES['resonance_hymt3_bridge'],
            'Base helper hashes changed.')
    with helper.verified_runtime(args.manifest, cancelled=args.stop_file.exists,
            approved_manifest_sha256=digest(args.manifest.read_bytes())) as (root, value, identity):
        identity = {**identity, 'wire_revision': WIRE_REVISION,
                    'base_context_protocol_sha256': WIRE_HASHES['resonance_hymt3_protocol'],
                    'base_context_bridge_sha256': WIRE_HASHES['resonance_hymt3_bridge'],
                    'experimental_protocol_sha256': experimental_identity(),
                    'production_wire': False}
        executables = [root / name for name in value['files']
                       if name.startswith('native/') and Path(name).name == 'llama-server.exe']
        require(len(executables) == 1, 'Expected exactly one pinned native server.')
        with tempfile.TemporaryDirectory(prefix='res09-terminology-') as temp:
            helper._cancel(args.stop_file.exists)
            result = bridge.serve(ExperimentalProtocol(base), executables[0],
                root / lock['assets']['model']['destination'], helper.checked_directory(temp),
                port=value['port'], cancelled=args.stop_file.exists, on_ready=ready, identity=identity)
    require(result == {'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False},
            'Native stop not confirmed.')
    json_file(args.output / 'bridge-stop.json', {'status': 'STOPPED', 'owned_family_stopped': True})


def validate_cases():
    require(len(CASES) == 12 and len({c[0] for c in CASES}) == 12, 'Case inventory changed.')
    require(sum(bool(c[5]) for c in CASES) == 5, 'Historical inventory changed.')
    require({(c[1], c[2]) for c in CASES} == {('en','uk'),('uk','en')}, 'Direction inventory changed.')
    for case, source, target, q, focused, historical in CASES:
        require(0 < len(q.encode('utf-8')) <= 512 and 0 < len(focused.encode('utf-8')) <= 2048,
                'Invalid UTF-8 bounds.')
        require(not historical or digest(q.encode('utf-8')) == historical, 'Historical source bytes changed.')
        require(not focused.startswith(MARKER) and 'https://' not in focused and 'sample_v1()' not in focused,
                'Baseline must omit reserved markers and literal code/destination.')
        require(case in TERMS and terminology_background(q, TERMS[case]) != focused, 'Term fixture missing.')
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
            require(profile.endpoint == info['endpoint'] and route == '/translate-context' and not headers,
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
        for index, (case, source, target, q, focused, historical) in enumerate(CASES):
            # Reuse historical focused output from #3581; no unchanged repeat.
            arms = [('terminology', terminology_background(q, TERMS[case]))]
            if not historical:
                arms.insert(0, ('focused', focused))
                if index % 2:
                    arms.reverse()
            for arm, bg in arms:
                request = translation_request(p, q, source, target, background=bg)
                expected_route, expected_body = _local_translation_wire(p, request)
                require(expected_route == '/translate-context' and expected_body ==
                    {'q':q,'source':source,'target':target,'format':'text','background':bg},
                    'Exact wire admission failed.')
                permit = JobApproval(secrets.token_hex(16), p.fingerprint,
                                     (request.fingerprint(p),), allow_loopback=True)
                count = len(calls)
                raw = gateway.perform(p, request, approval=permit,
                    operation_id=secrets.token_hex(16), estimated_micros=0)
                require(len(calls) == count + 1 and calls[-1]['body'] == expected_body
                        and calls[-1]['response_sha256'] == digest(raw), 'Wire identity mismatch.')
                result = decode_translation_response(request, raw, profile=p)
                rows = gateway.ledger.report(permit.job_id)
                require(len(rows) == 1 and rows[0]['estimate_micros'] == 0
                        and rows[0]['state'] == 'complete'
                        and rows[0]['request_hash'] == request.fingerprint(p),
                        'Exact zero-reservation receipt missing.')
                require(bool(result['text'].strip()), 'Empty actual model reply.')
                evidence = dict(calls[-1], case=case, arm=arm, source_sha256=digest(q.encode('utf-8')),
                    historical_source_sha256=historical or None, background_sha256=digest(bg.encode('utf-8')),
                    terminology_hint=TERMS[case] if arm == 'terminology' else None,
                    experimental_protocol_sha256=experimental_identity(),
                    approval_request_hash=request.fingerprint(p), translation=result['text'],
                    ledger=rows[0])
                log.write(json.dumps(evidence, ensure_ascii=False, allow_nan=False) + '\n')
                log.flush()
    require(len(calls) == 19, 'Incomplete terminology arm inventory.')
    json_file(args.output / 'summary.json', {'status':'EXPERIMENTAL_TERMINOLOGY_EXECUTED',
        'gateway':GATEWAY,'cases':len(CASES),'calls':len(calls),'historical_cases':5,
        'reused_historical_focused_run':48261016859,'fresh_pairs':7,
        'terminology_notice':TERMINOLOGY_NOTICE,'experimental_protocol_sha256':experimental_identity(),
        'production_wire':False,'quality':'NOT_RUN','human_review':'NOT_RUN','installed_product':False})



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
    require(info.get('wire_revision') == WIRE_REVISION and info.get('production_wire') is False
            and info.get('base_context_protocol_sha256') == WIRE_HASHES['resonance_hymt3_protocol']
            and info.get('base_context_bridge_sha256') == WIRE_HASHES['resonance_hymt3_bridge']
            and info.get('experimental_protocol_sha256') == experimental_identity(),
            'Unexpected experimental bridge identity.')


def parent(args):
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
