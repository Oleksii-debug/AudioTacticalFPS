"""Exact receiver: integrated CLI, durable /11 jobs and native Hy-MT3 runtime.

Extended fictional documents and actual terminal-mark replay; no private text or output rewriting. No manual
quality or installed-product claim. The ordinary integrated runtime is used.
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
GATEWAY = '118b17802539e0865c260f6bb6875a9a27b4605f'
CLI_BLOB = '85bbee32df13deb643d7309f711397daffae143d'
WIRE_HASHES = {
    'resonance_hymt3_protocol': 'cb1f439798aca2527d5eda00fc557a879c746fda4b3605f3888864b1d85fd54c',
    'resonance_hymt3_bridge': 'aa147082177b65af131eef4402b506dff9d94612441b6191cf58fc636c660784',
}
CASES = [
  [
    "en",
    "uk",
    "# Field report: a workshop and a public archive\n\n## 1. Inspection\nOn 24 November 2026, Olena Marchenko and Mykola Kovalenko met the engineer at the east entrance. The spring that held the pressure plate had fractured during the spring inspection, but no one had yet established whether the fracture began before the inspection. A spare spring was kept in a sealed envelope marked QX-17. The engineer did not replace the original component until its photograph and measurement had been recorded. The measured length was 1.25 metres, not 12.5 metres.\n\n## 2. Machinery and water\nTwo cranes were standing beside the construction site while a third machine was being repaired inside the workshop. The kitchen tap was leaking, but that fault was recorded separately from the crane inspection. A natural spring fed the stream below the old bridge. The report distinguishes the source of the water from the mechanical spring and from the season. The pressure reading was 0.125 bar, and a second reading of 0.250 bar was taken after the valve was closed. Neither measurement is an estimate of the other.\n\n## 3. Archive correspondence\nIryna Bondarenko, the archivist, said, “Do not replace the original quotation, even when a later interpretation is more convincing.” She recorded the statement under A_B-09 and attached a reference to the original page. A corrected transcription is not a new original. The clerk entered 42 euros in the ledger at the bank and later met the courier on the river bank. The meaning of the word bank depends on the event being described. The signed note remains available even if an editor subsequently improves the wording.\n\n## 4. Measurements and findings\nThe team collected 17 observations from three test benches, but only 11 could be independently verified. The technician rejected the remaining six because the instrument had been disconnected during calibration. No observation demonstrates that resonance caused the fracture. It is possible that the load contributed to the damage, but that is a hypothesis, not a finding. The report must preserve this distinction. In the margin the technician wrote, “The value of the measurement is not the same as the meaning of the observation.”\n\n## 5. Clinical note\nA patient received two sealed doses from the nurse, but did not take the second dose. The investigator did not claim that the medicine caused the patient's later symptoms. The time of the delivery, the time of the interview, and the time recorded in the patient diary were different. Do not turn the absence of evidence into evidence that an event did not happen. The consent form covers the anonymous case description only, not the publication of a medical record. This example is fictional and contains no actual patient information.\n\n## 6. Document control\nThe first edition of the report is read-only. The revised edition may correct an obvious spelling mistake without changing a quotation attributed to an earlier source. Each translated chapter must refer to the unchanged edition, and each approved fragment must retain its own receipt. A cancellation after the first approved fragment must not cause that fragment to be sent again when the task restarts. The derivative and the original should remain available in separate files. The label DOC-42 identifies the edition, not the person who wrote it.\n\n## 7. A final visit\nThe following morning, the courier reached an old castle whose wooden door had a new lock. The key was found near the natural water source, not beside the pressure instrument. At the end of the visit, the archivist placed the evidence in a sealed box and wrote a short description of the contents. She refused to classify a tentative explanation as a confirmed finding. The document closes with a sentence for the next investigator: “Preserve the distinction between the source, the translation, and the interpretation.”\n\n## 8. Appendix\nThe reference numbers QX-17, A_B-09 and DOC-42 refer to three different records. They must not be joined or replaced with translated words. The dates 24 November 2026 and 25 November 2026 refer to two different days. The report records 17 observations, 11 verified observations, and six observations excluded from the final table. A reader should be able to recover the original record and the separate translation after restarting the application. No external translation account or credential is required for this exercise.",
    "Technical and archival report. Mechanical spring, season and natural water source are distinct; cranes lift loads, a tap controls water, bank can be financial or geographic, castle and lock are distinct. Preserve factual measurements, negation, quotations and identifiers."
  ],
  [
    "uk",
    "en",
    "# Звіт про музей, лабораторію та архів\n\n## 1. Підготовка до огляду\n24 листопада 2026 року Олена Марченко та Микола Коваленко зустріли інженера біля східного входу до старовинного замку. На дерев'яних дверях був новий замок, але його ще не замкнули. Ключ від дверей лежав у конверті з позначкою QX-17. Інженер не дозволив замінити старий пристрій, доки майстер не описав його стан і не записав точні розміри. Довжина деталі становила 1,25 метра, а не 12,5 метра.\n\n## 2. Майстерня\nБіля будівельного майданчика працювали два крани, а третій механізм перебував у майстерні на ремонті. Майстер замінив кран на кухні, бо з нього витікала вода. Він пояснив, що кухонний пристрій не має стосунку до вантажопідйомної техніки. Пружина зламалася під час весняної перевірки, але причини пошкодження ще не встановлено. Тиск становив 0,125 бара; після закриття клапана прилад показав 0,250 бара. Ці показники не можна ототожнювати.\n\n## 3. Архів\nАрхівістка Ірина Бондаренко сказала: «Не замінюйте оригінальну цитату, навіть якщо нове тлумачення видається переконливішим». Вона внесла запис A_B-09 до реєстру й додала посилання на відповідну сторінку. Виправлена розшифровка не є новим оригіналом. Бухгалтерка внесла 42 євро в банку, а згодом зустріла кур'єра на березі річки. У звіті слід зберегти відмінність між фінансовою установою та місцем біля води. Підписана примітка має залишатися доступною після редагування перекладу.\n\n## 4. Вимірювання\nКоманда зібрала 17 спостережень на трьох стендах. Незалежно перевірити вдалося лише 11. Решту шість записів вилучили з підсумкової таблиці, оскільки під час калібрування прилад був від'єднаний. Жодне спостереження не доводить, що резонанс спричинив поломку. Навантаження могло вплинути на стан деталі, проте це гіпотеза, а не встановлений факт. Дослідник додав примітку: «Числове значення показника і смисл спостереження — різні поняття».\n\n## 5. Навчальний клінічний приклад\nПацієнт отримав від медсестри дві запаковані дози, однак другу дозу не прийняв. Дослідник не стверджував, що ліки спричинили подальші симптоми. Час видачі препарату, час розмови та час у щоденнику відрізнялися. Відсутність доказу не означає доказу відсутності події. Згода поширюється лише на анонімний навчальний опис, а не на публікацію медичного запису. Цей приклад вигаданий і не містить справжніх даних пацієнта.\n\n## 6. Керування документами\nПерше видання звіту доступне тільки для читання. У новому виданні можна виправити очевидну друкарську помилку, але не можна змінювати слова, які автор процитував з іншого джерела. Кожний перекладений розділ має посилатися на незмінне видання. Після скасування перекладу підтверджені фрагменти повинні залишатися доступними. Перезапуск не повинен повторно надсилати вже підтверджений фрагмент. Оригінал і похідний документ потрібно зберігати в окремих файлах. Позначка DOC-42 стосується видання, а не особи.\n\n## 7. Наступний день\nУранці кур'єр прийшов до старовинного замку та зустрів майстра біля природного джерела води. Ключ від дверей знайшли поруч із джерелом, а не біля вимірювального пристрою. Архівістка поклала матеріали в опечатану коробку й описала їхній вміст. Вона не дозволила назвати попереднє пояснення підтвердженим висновком. Наприкінці запису залишила настанову: «Розрізняйте джерело, переклад і тлумачення». Майстер погодився перевірити наступний розділ окремо.\n\n## 8. Додаток\nНомери QX-17, A_B-09 та DOC-42 позначають три різні записи. Не можна об'єднувати їх або замінювати словами іншої мови. Дати 24 листопада 2026 року та 25 листопада 2026 року стосуються різних днів. Зі 17 спостережень 11 перевірено, а шість вилучено з підсумкової таблиці. Після перезапуску застосунку читач повинен мати доступ до початкового тексту та окремого перекладу. Для цієї перевірки не потрібні зовнішній обліковий запис чи платний постачальник.",
    "Museum, workshop and archival report. Замок can mean castle or lock, кран a crane or tap, ключ opens a door and джерело is a water source or cited evidence. Received a dose is not the same as took it. Preserve facts, dates, identifiers and quotations."
  ]
]


# Fresh synthetic chapters. No reference translation is supplied to the model.
MARKS = ('QX-17. ', 'QX-17? ', 'DOC-42! ', 'A_B-09?! ',
         '«DOC-42?!», ', '(QX-17!). ', '[A_B-09?]; ', '“QX-17!”: ')
EXTRA = {
    'en': """\n\n## 9. Two registers at the dispensary
The pharmacist recorded the time at which the medicine left the counter, not the time at which the patient swallowed it. The nurse kept a separate register for actual administration. Olena received two sealed doses at 08:15. She swallowed the first dose at 09:00 and returned the second unopened at 11:30. Neither the delivery record nor the signature on the envelope proves that the patient took the second dose. The investigator compared the registers without changing either source.

## 10. Messages in the archive
The archivist asked: did the courier take QX-17? The engineer replied that he had inspected only the envelope. The supervisor wrote: do not discard DOC-42! The clerk preserved the order and recorded the correction in a separate note. A junior assistant protested: did anyone authorize the removal of A_B-09?! The manager explained that the question concerned a different box. Each question or instruction remains separate from the following sentence.

## 11. Two cranes and a bank
An operator stopped the crane near the construction site while a pair of cranes rested on the riverbank. The crane operator then crossed the bridge and deposited the workshop's receipts at the bank. The deposit slip was not a receipt for a repaired machine. During the spring inspection, the engineer found a broken spring in the hydraulic assembly. The spring beside the path supplied drinking water. The measurements described three distinct objects, not three names for one object.

## 12. Publication record
The editor retained the original report with the heading, date and author. The published edition could correct a typing mistake in an explanatory paragraph but could not silently alter an exact quotation. Mykola Kovalenko signed the change log on 26 November 2026. Of 18 entries, 13 were confirmed and five remained unresolved. The editor did not infer that the five entries were false. The revised explanation and its source must be available separately after restart.
""",
    'uk': """\n\n## 9. Два журнали в аптеці
Фармацевт записав час видачі препарату, а медична сестра вела окремий журнал його фактичного введення пацієнтові. Олена отримала дві запечатані дози о 08:15. Першу дозу вона прийняла о 09:00, а другу повернула нерозкритою об 11:30. Підпис у журналі видачі не є підтвердженням приймання другої дози. Перевіряльник зіставив записи, не змінюючи оригіналів.

## 10. Повідомлення в архіві
Архівістка запитала: чи забрав кур'єр QX-17? Майстер відповів, що оглянув лише конверт. Керівник написав: не викидайте DOC-42! Секретар зберіг розпорядження та записав виправлення окремою приміткою. Молодший помічник вигукнув: хіба хтось дозволив вилучити A_B-09?! Керівник пояснив, що йшлося про іншу коробку. Запитання та накази залишилися окремими від наступних речень.

## 11. Замок, кран і ключ
Біля старовинного замку робітники перевірили новий дверний замок. Кран підіймав металеву балку, а з водопровідного крана повільно капала вода. Ключ до дверей лежав біля природного джерела. Ключ до шифру був записаний в іншому документі. У звіті джерелом відомостей назвали письмовий протокол, а не воду. Майстер не об'єднував ці поняття тільки тому, що вони мають однакові назви.

## 12. Запис про публікацію
Редактор зберіг оригінальний звіт із заголовком, датою та ім'ям автора. У новому виданні можна виправити друкарську помилку в пояснювальному абзаці, але не можна непомітно змінити точну цитату. Микола Коваленко підписав журнал змін 26 листопада 2026 року. Із 18 записів підтверджено 13, а п'ять залишилися неперевіреними. Редактор не стверджував, що ці п'ять записів неправдиві. Після перезапуску читач має отримати доступ до оригіналу та окремого пояснення.
""",
}
for case in CASES:
    case[2] += EXTRA[case[0]]
    if case[0] == 'en':
        case[2] += '\n\n## 13. Exact labels and references\nThe archivist read «DOC-42?!», then opened the index. The editor stopped at (QX-17!). The next record was [A_B-09?]; the clerk then read “QX-17!”: it identified the envelope. Keep `sample_v1()` as code and consult [the appendix](https://example.invalid/archive).'
    else:
        case[2] += '\n\n## 13. Точні позначки й посилання\nАрхівістка прочитала «DOC-42?!», потім відкрила покажчик. Редактор зупинився на (QX-17!). Наступний запис мав позначку [A_B-09?]; секретар прочитав “QX-17!”: вона позначала конверт. Збережіть `sample_v1()` як код і перегляньте [додаток](https://example.invalid/archive).'
    case[3] += (' The counter register records when sealed medicine is handed over;'
                ' a separate clinical register records what actually enters the patient.'
                ' The second dose remains unopened.')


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
    result = helper.run(args.manifest, cancelled=args.stop_file.exists, on_ready=ready,
                        approved_manifest_sha256=digest(args.manifest.read_bytes()))
    require(result == {'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False},
            'Native stop not confirmed.')
    json_file(args.output / 'bridge-stop.json', {'status': 'STOPPED', 'owned_family_stopped': True})


def exercise(args, info, local):
    project = args.gateway / 'carr-library'
    # Source-only isolated entry: the existing ingest code imports bootstrap
    # from the project root, not from the src package.
    sys.path[:0] = [str(project / 'src'), str(project)]
    from carr_library import translation_cli as cli
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation import TranslationService, language_approval
    from carr_library.assistant.translation_state import HYMT_NEW_CONTEXT_SCHEMA, job_parts, rendered_translation
    from carr_library.providers import (BudgetLedger, DirectTransport, ProviderGateway,
                                        ProviderProfile, ProfileStore, HYMT_CONTEXT_MODEL)
    require(HYMT_CONTEXT_MODEL == FAMILY, 'Wrong gateway model alias.')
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
            require(set(body) == {'q','source','target','format','background'} and body['format'] == 'text',
                    'Unexpected contextual request.')
            raw = super().post(profile, route, payload, headers, **kwargs)
            calls.append({'body': body, 'request_sha256': digest(payload),
                          'response_sha256': digest(raw), 'response_hex': raw.hex()})
            return raw

    app = LibraryApp(local / 'library')
    vault = NoVault()
    profiles = ProfileStore(app.root / 'api-connections.json', vault)
    profile = profiles.save(ProviderProfile(id='context-local', name='Hy-MT3 synthetic qualification',
                provider='libretranslate-local', endpoint=info['endpoint'], model=FAMILY,
                capabilities=('translation',), local=True))
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'),
                              vault=vault, transport=ObservedTransport())
    def new_service():
        return TranslationService(app.root, profiles=profiles, gateway=gateway)
    service = new_service()
    service.refresh_languages(profile, approval=language_approval(profile))
    def invoke(service, command, *params, expected=0):
        stream = io.StringIO()
        with redirect_stdout(stream):
            code = cli.main.__wrapped__(['--data-dir', str(app.root), command, *params],
                                       service_factory=lambda _: service)
        result = json.loads(stream.getvalue())
        require(code == expected, 'Unexpected CLI result: ' + repr(result))
        return result

    summaries = []
    for source, target, original, background in CASES:
        start = len(calls)
        input_file, context_file = local / (source + '.txt'), local / (source + '-context.txt')
        input_file.write_bytes(original.encode('utf-8'))
        context_file.write_bytes(background.encode('utf-8'))
        common = ('--profile', profile.id, '--input', str(input_file), '--source', source,
                  '--target', target, '--markdown', '--budget-micros', '0', '--background-file', str(context_file))
        preview = invoke(service, 'preview', *common)
        require(preview['schema'] == 'carr-translation-review/3' and preview['job_schema'] == HYMT_NEW_CONTEXT_SCHEMA
                and preview['background_sha256'] == digest(background.encode('utf-8'))
                and preview['background'] == background and len(calls) == start,
                'Preview failed to bind exact context without inference.')
        approved = ('--approve-profile', profile.fingerprint, '--approve-preview',
                    preview['review_sha256'], '--approve-transfer')
        context_file.write_bytes(b'Changed context.')
        refused = invoke(service, 'queue', *common, *approved, expected=1)
        require(refused['status'] == 'error' and 'Preview and approve' in refused['message']
                and len(calls) == start, 'Changed context was not refused before inference.')
        context_file.write_bytes(background.encode('utf-8'))
        queued = invoke(service, 'queue', *common, *approved)
        require(queued['status'] == 'queued' and len(calls) == start, 'Queue unexpectedly executed.')
        jobid = queued['id']
        initial = service.jobs.load(jobid)
        parts, mask = job_parts(initial)
        remote = [index for index, value in enumerate(mask) if value]
        require(initial['schema'] == HYMT_NEW_CONTEXT_SCHEMA and initial['source_text'] == original
                and initial['background'] == background and 6 <= len(remote) <= 80,
                'Unexpected initial contextual checkpoint or chunk count.')
        require(initial['approval']['max_calls'] == len(remote), 'Unexpected approval count.')
        levels = [row['level'] for document in initial['structure']['documents']
                  for row in document['sections'] if row['kind'] == 'heading']
        require(levels == [1] + [2]*13, 'Explicit Markdown heading capture was not applied.')
        for token in (*MARKS, '`sample_v1()`', 'https://example.invalid/archive'):
            require(sum(token in part for part, remote_mask in zip(parts, mask) if not remote_mask) == 1,
                    'Expected exactly one literal chunk for ' + token)
        require(not any('sample_v1()' in parts[i] or 'https://example.invalid/archive' in parts[i]
                        for i in remote), 'Explicit Markdown literal was sent to inference.')
        stop = Event()
        def progress(completed, total, message):
            if completed >= remote[0] + 1:
                stop.set()
        result = service.resume(jobid, cancelled=stop.is_set, progress=progress,
                                expected_job_sha256=queued['job_sha256'])
        require(result['status'] == 'paused' and len(calls) == start + 1, 'Expected one real call before pause.')
        paused = service.jobs.load(jobid)
        json_file(args.output / (source + '-paused.json'), paused)
        require(len(paused['receipts']) == remote[0] + 1 and paused['pending'] is None,
                'Expected a durable accepted prefix without an uncertain request.')
        # A missing approved inventory must stop a reopened job without replay.
        service = new_service()
        cache = service.jobs.cache_path(profile)
        held = cache.with_suffix('.res09-held')
        require(cache.is_file() and not held.exists(), 'Unexpected inventory path.')
        original_cache = cache.read_bytes()
        ledger_before = gateway.ledger.report(jobid)
        os.replace(cache, held)
        try:
            try:
                service.resume(jobid)
            except ValueError as exc:
                require('inventory changed' in str(exc), 'Wrong inventory rejection: ' + str(exc))
            else:
                raise ValueError('Missing inventory was admitted.')
            require(service.jobs.load(jobid) == paused and len(calls) == start + 1
                    and gateway.ledger.report(jobid) == ledger_before,
                    'Inventory rejection altered accepted receipts or repeated inference.')
        finally:
            os.replace(held, cache)
        require(cache.read_bytes() == original_cache, 'Inventory restoration changed bytes.')
        json_file(args.output / (source + '-inventory-replay.json'), {
            'status': 'PASS', 'cache_sha256': digest(original_cache),
            'checkpoint_unchanged': True, 'ledger_unchanged': True, 'new_calls': 0})
        inspected = invoke(service, 'inspect', '--job', jobid)
        require(inspected['background_sha256'] == digest(background.encode('utf-8')),
                'Reopened context identity changed.')
        result = invoke(service, 'run', '--job', jobid, '--allow-network',
                        '--approve-job-sha256', inspected['job_sha256'])
        require(result['status'] == 'complete', 'Real contextual job did not complete.')
        finished = service.jobs.load(jobid)
        require(finished['receipts'][:len(paused['receipts'])] == paused['receipts']
                and len(calls) - start == len(remote), 'Accepted prefix was changed or replayed.')
        ledger = gateway.ledger.report(jobid)
        require(len(ledger) == len(remote) and len({row['id'] for row in ledger}) == len(remote)
                and all(row['estimate_micros'] == 0 and row['state'] == 'complete' for row in ledger),
                'Unexpected ledger reservation or duplicate.')
        actual = calls[start:]
        for index, wire in zip(remote, actual):
            row = finished['receipts'][index]
            require(wire['body'] == {'q':parts[index],'source':source,'target':target,'format':'text',
                    'background':background} and wire['response_sha256'] == row['response_sha256']
                    and json.loads(bytes.fromhex(wire['response_hex']))['translatedText'] == row['text'],
                    'Wire/receipt binding failed.')
        export = args.output / ('export-' + source)
        invoke(service, 'export', '--job', jobid, '--destination', str(export))
        manifest = json.loads((export / 'translation-provenance.json').read_text(encoding='utf-8'))
        require((export / 'original.txt').read_bytes() == original.encode('utf-8')
                and manifest['schema'] == 'carr-translation-export/5'
                and manifest['background_sha256'] == digest(background.encode('utf-8'))
                and 'background' not in manifest and bool(rendered_translation(finished).strip()),
                'Original, derivative or context lineage failed.')
        require(all(digest((export / name).read_bytes()) == expected for name, expected in manifest['files'].items()),
                'Export hash mismatch.')
        derivative = (export / 'translated.txt').read_bytes().decode('utf-8')
        structured = json.loads((export / 'structured-translation.json').read_text(encoding='utf-8'))
        rows = [row for document in structured['documents'] for row in document['sections']]
        require([row['level'] for row in rows if row['kind'] == 'heading'] == levels,
                'Markdown heading levels changed at export.')
        require(''.join(row['text'] for row in rows) == original,
                'Structured original changed.')
        require(derivative.count('`sample_v1()`') == 1 and
                derivative.count('https://example.invalid/archive') == 1,
                'Markdown code or link destination was changed.')
        json_file(args.output / (source + '-markdown-replay.json'), {
            'status': 'PASS', 'heading_levels': levels,
            'literal_code': 'sample_v1()', 'literal_destination': 'https://example.invalid/archive',
            'source_sha256': digest(original.encode('utf-8')),
            'derivative_sha256': digest(derivative.encode('utf-8'))})
        mark_results = []
        for seam in MARKS:
            require(original.count(seam) == 1, 'Expected one source seam: ' + seam)
            seam_rows = [index for index, row in enumerate(finished['receipts'])
                         if not mask[index] and seam in row['text']]
            mark_results.append({'seam': seam, 'literal_receipt_indices': seam_rows,
                'derivative_seam_count': derivative.count(seam),
                'status': 'PASS' if len(seam_rows) == 1 and derivative.count(seam) == 1 else 'FAIL'})
        seam_ok = all(row['status'] == 'PASS' for row in mark_results)
        json_file(args.output / (source + '-terminal-replay.json'), {
            'source_sha256': digest(original.encode('utf-8')),
            'derivative_sha256': digest(derivative.encode('utf-8')),
            'marks': mark_results, 'terminal_status': 'PASS' if seam_ok else 'FAIL',
            'professional_quality': 'NOT_RUN'})
        json_file(args.output / (source + '-complete.json'), finished)
        json_file(args.output / (source + '-ledger.json'), ledger)
        json_file(args.output / (source + '-wire.json'), actual)
        before = len(calls)
        require(service.resume(jobid)['status'] == 'complete' and len(calls) == before,
                'Completed job unexpectedly replayed.')
        summaries.append({'direction': source + '-' + target, 'original_bytes': len(original.encode('utf-8')), 'calls': len(remote),
                          'prefix_receipts': len(paused['receipts']), 'export_files': len(manifest['files']) + 1,
                          'terminal_status': 'PASS' if seam_ok else 'FAIL'})
    json_file(args.output / 'summary.json', {'status': 'SOURCE_COMPOSITION_EXECUTED', 'gateway': GATEWAY,
              'cli_blob': CLI_BLOB, 'directions': summaries, 'quality': 'NOT_RUN',
              'installed_product': False, 'native_keyboard_nvda': 'NOT_RUN'})
    require(all(row['terminal_status'] == 'PASS' for row in summaries), 'Postmerge terminal punctuation replay failed.')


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
    require(info.get('wire_revision') == 'explicit-context/1'
            and info.get('context_protocol_sha256') == WIRE_HASHES['resonance_hymt3_protocol']
            and info.get('context_bridge_sha256') == WIRE_HASHES['resonance_hymt3_bridge'],
            'Unexpected integrated bridge identity.')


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
