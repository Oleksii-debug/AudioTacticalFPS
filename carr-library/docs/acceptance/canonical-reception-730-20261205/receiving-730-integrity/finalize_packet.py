"""Preserve actual source/installed receiving evidence after both finish."""
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).parent
REPO = Path('/resonance-work-65d05310cdc5/integration-work')
COMMIT = '730934e44f4761453443677a36336aaf78c03c84'
TREE = '224082dc8c809abe743ec5d81e7487f2470bbab2'
DESTINATION = Path('/workspace/scratch/65d05310cdc5/evidence-temp/receiving-integration-730934e4')

def read(name):
    return json.loads((HERE / name).read_text())

source = read('source-combined.json')
initial = read('source-strict.json')
retake = read('source-failed-retake/source-strict.json')
installed = read('installed-strict.json')
plan = read('qualification-plan.json')
wheel = read('wheel-source-verification.json')
binding = read('preserved-wheel-source-verification.json')
preservation = read('wheel-preservation.json')
assert plan['source_commit'] == COMMIT and plan['source_tree'] == TREE
for outcome in (source, installed):
    assert outcome['status'] == 'PASS'
    assert outcome['source_commit'] == COMMIT and outcome['source_tree'] == TREE
    assert outcome['selected_suites'] == plan['complete_modules']
    assert outcome['source_inventory_unchanged_and_equal_to_committed_candidate']
    assert len(outcome['suites']) == len(set(outcome['selected_suites'])) == 65
    assert all(row['status'] == 'PASS' and row['failed'] == row['skipped'] == row['pytest_exit'] == 0
               for row in outcome['suites'])
assert source['source_sha256_before_and_after'] == installed['source_sha256_before_and_after']
assert initial['status'] == 'FAIL' and initial['returncode'] == 1
assert retake['status'] == 'PASS' and retake['returncode'] == 0
assert source['returncode'] is None and installed['returncode'] == 0
assert [(r['suite'], r['passed']) for r in source['suites']] == [(r['suite'], r['passed']) for r in installed['suites']]
assert installed['declared_python_files_per_child'] == [482] * 65
assert wheel['state'] == binding['state'] == 'PASS'
assert binding['verification']['payload_files'] == 554 and binding['verification']['required_runtime_files'] == 482
preserved = Path(preservation['preserved_wheel'])
assert sha256(preserved.read_bytes()).hexdigest() == wheel['wheel_sha256'] == binding['wheel_sha256']
git = lambda *a: subprocess.check_output(['git', '-C', str(REPO), *a], text=True).strip()
assert git('rev-parse', 'HEAD') == COMMIT and git('rev-parse', 'HEAD^{tree}') == TREE
assert not git('status', '--porcelain')
logs = []
for path in sorted(HERE.rglob('*.stdout.log')):
    raw = path.read_bytes()
    compressed_path = path.with_suffix(path.suffix + '.gz')
    compressed = compressed_path.read_bytes()
    assert gzip.decompress(compressed) == raw
    logs.append(dict(raw_path=str(path.relative_to(HERE)), raw_bytes=len(raw), raw_sha256=sha256(raw).hexdigest(),
        compressed_path=str(compressed_path.relative_to(HERE)), compressed_bytes=len(compressed),
        compressed_sha256=sha256(compressed).hexdigest(), lossless_round_trip=True))
assert len(logs) == 6
(HERE / 'compressed-log-verification.json').write_text(json.dumps(dict(state='PASS', logs=logs), indent=2) + '\n')
storage = {str(path): dict(device=os.stat(path).st_dev, free_bytes=shutil.disk_usage(path).free)
    for path in (REPO, HERE, Path('/resonance-work-65d05310cdc5/integration-temp'), Path('/workspace/scratch/65d05310cdc5'))}
(HERE / 'final-source-and-storage.json').write_text(json.dumps(dict(
    state='PASS', observed_utc=datetime.now(timezone.utc).isoformat(),
    source_commit=COMMIT, source_tree=TREE, entire_worktree_clean=True,
    source_and_installed_inventories_equal=True, final_storage=storage,
    limits='Original product and ci_check budgets, jobs1, default256MiB reserve; only six complete source modules retaken after NumPy repair; no prebinding override.'), indent=2) + '\n')
count = source['unique_passed_cases']
rows = '\n'.join(f"| `{r['suite']}` | {r['passed']} | {installed['suites'][i]['passed']} |" for i, r in enumerate(source['suites']))
readme = f'''# DONE: перевірка зібраної версії 730934e4

Точна локальна зафіксована версія: `{COMMIT}`, дерево `{TREE}`.
Це перевірка приймальної збірки перед публікацією; віддалене походження цього локального commit не заявляється.

## Фактично виконано

- SOURCE: **{count} унікальних випадків** у65 повних модулях підтверджено поєднанням59 початкових успішних модулів та успішного повтору6 повних модулів; сума часу двох фактичних процесів {source['elapsed_seconds']:.6f} с.
- INSTALLED: ті самі 65 повних модулів, **{installed['unique_passed_cases']} PASS / 0 FAIL / 0 SKIP**, exit0; {installed['elapsed_seconds']:.6f} с.
- Кожен із 65 дочірніх процесів установленого прогону підтвердив точні байти всіх **482 Python-файлів** власного встановленого пакета.
- Повні інвентарі вихідних даних до/після обох прогонів однакові й відповідають зафіксованій версії. Робоче дерево залишилося чистим.
- INSTALLED запущено один раз. Для SOURCE повний список65 запущено один раз, після чого повторено тільки6 модулів із фактичною проблемою тестового середовища. Кількість випадків виміряна з JUnit-результатів; історичне число4387 не підставлялося.

## Початковий збій тестового середовища збережено

Перший SOURCE-прогін завершився FAIL/exit1: {initial['unique_passed_cases']} PASS, 0 невдалих тестів, {sum(r['skipped'] for r in initial['suites'])} повідомлень SKIP,59 успішних та6 неприйнятих модулів за {initial['elapsed_seconds']:.6f} с. У власному свіжому venv пропущено залежність NumPy під час підготовки; ізольований find_spec підтвердив її відсутність. Шість модулів використовували pytest.importorskip('numpy'), а суворий штатний runner правильно відхилив неповне виконання. Один SKIP стосується колекції цілого модуля й не рахується одним майбутнім тестом.

Проєкт і його workflow оголошують numpy==2.3.5. До вузького каталогу залежностей тільки для читання додано лише вже наявні numpy, numpy.libs та numpy-2.3.5.dist-info із primary runtime; версія й фактичний шлях імпорту зафіксовані в numpy-dependency-repair.json. Жодного guard або fixture не змінено.

Повторено тільки6 повних модулів: {retake['unique_passed_cases']} PASS/0FAIL/0SKIP,exit0 за {retake['elapsed_seconds']:.6f} с. `source-combined.json` зберігає початковий FAIL, окремий повтор та фінальний список65 без подвійного зарахування. Фактичних PASS-повідомлень у двох SOURCE-процесах {source['actual_source_pass_reports_including_retake']}; {source['previously_passed_case_reports_in_rechecked_modules']} з них належать випадкам, що вже проходили в початково неприйнятих модулях. Композиції не присвоєно вигаданий exit0: її returncode=null, фактичні коди процесів [1,0].

## Пакет та ізоляція

Свіже wheel збудовано один раз зі знімка Git саме цієї версії. Стандартний `source_wheel.verify_application_wheel` перевірив **554 файли пакета / 482 Python-файли**. Збережена копія повторно перевірена без перебудови або нового запуску тестів.

Файл: `{preserved}`.
Розмір: {preserved.stat().st_size} байтів.
SHA256: `{wheel['wheel_sha256']}`.

Середовище: `/resonance-work-65d05310cdc5/reader-reception-730934-qualification/environment`.
TMPDIR/TEMP/TMP: `/resonance-work-65d05310cdc5/integration-temp`, окремий каталог0700 на справжньому файловому пристрої34.
Параметри продукту й `ci_check.py`, послідовний jobs1 та звичайний резерв256MiB не змінювалися. Немає підміни імпортів з боку допоміжного скрипту; працює штатна перевірка походження та штатний захист spawn у зафіксованому `ci_check.py`.
Логи не надають окремого лічильника всіх викликів spawn-захисту; число65 стосується перевірок походження процесів вибраних модулів.

Власний venv використовує вже наявні залежності тільки для читання. Спільне тестове середовище й попередні wheel c1d6/adf/69/298 не змінені. Інсталяція: no-index, no-deps, no-compile; pip check PASS. Окремий ізольований імпорт перевірив12 модулів, зокрема всі три нові runtime-модулі цієї версії. Завантажень залежностей чи моделей не було.

## Походження доказів

`qualification-plan.json` містить точний перелік65 модулів. `run_reception.py` тільки передає цей перелік незміненому `run_exact.py`, який запускає незмінений штатний `scripts/ci_check.py`. `source-strict.json` і `installed-strict.json` містять фактичні команди, час, кількості, SHA256 усіх перевірених джерел до/після та контрольні суми stdout.

Усі шість повних stdout-логів, включно з початковим FAIL та окремим повтором, збережені без втрат у gzip; `compressed-log-verification.json` підтверджує точний збіг розпакованих байтів. Стиснення використовує mtime0. Маніфест включає всі файли цього пакета, крім самого себе.

Ці докази стосуються LinuxPython3.12.16 і зазначених65 модулів. Windows, інсталятор, фізичне відтворення, NVDA та нейронні моделі тут **NOT_RUN**. Окремі перевірки runner-контролів і діаризації іншого агента не зараховані до цих65 або їхніх тестів.

## Фактичні кількості за модулями

| Повний модуль | SOURCE PASS | INSTALLED PASS |
|---|---:|---:|
{rows}
'''
(HERE / 'README_UK.md').write_text(readme)
files = []
for path in sorted(HERE.rglob('*')):
    if not path.is_file() or path.name == 'manifest.json' or path.name.endswith('.stdout.log'):
        continue
    assert path.suffix not in ('.pyc', '.pyo') and '__pycache__' not in path.parts
    data = path.read_bytes()
    if path.suffix in ('.py', '.json', '.md'):
        assert all(line.rstrip(' \t') == line for line in data.decode().splitlines()), path.name
    files.append(dict(path=str(path.relative_to(HERE)), bytes=len(data), sha256=sha256(data).hexdigest()))
manifest = dict(schema='receiving-integration-qualification-packet/1', state='PASS_AFTER_RECORDED_DEPENDENCY_REPAIR',
    created_utc=datetime.now(timezone.utc).isoformat(), source_commit=COMMIT, source_tree=TREE,
    whole_modules=65, source_passed=count, installed_passed=installed['unique_passed_cases'],
    final_failed=0, final_skipped=0, source_targeted_retake_modules=6,
    initial_source=source['initial'], targeted_source_retake=source['targeted_retake'],
    actual_source_pass_reports=source['actual_source_pass_reports_including_retake'],
    source_elapsed_seconds=source['elapsed_seconds'],
    installed_elapsed_seconds=installed['elapsed_seconds'], installed_origin_checks=65,
    python_files_per_child=482, same_suite_cases=True, source_and_installed_inventories_equal=True,
    wheel=dict(path=str(preserved), bytes=preserved.stat().st_size, sha256=wheel['wheel_sha256'],
        payload_files=554, python_files=482, exact_local_source_binding='PASS'),
    default_budgets_and_reserve_unchanged=True, raw_stdout_logs_preserved_losslessly=len(logs),
    files_excluding_manifest=files, file_count_including_manifest=len(files)+1,
    scope='Exact local730 receiving65 source and ordinary isolated installed on Linux; no Windows/final-product acceptance inferred.')
(HERE / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
DESTINATION.mkdir()
for name in [row['path'] for row in files] + ['manifest.json']:
    destination = DESTINATION / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HERE / name, destination)
    assert destination.read_bytes() == (HERE / name).read_bytes()
print(json.dumps(dict(state='PASS', packet=str(DESTINATION),
    files=len(files)+1, bytes=sum(path.stat().st_size for path in DESTINATION.rglob('*') if path.is_file()),
    manifest_sha256=sha256((DESTINATION / 'manifest.json').read_bytes()).hexdigest(),
    source_passed=count, installed_passed=installed['unique_passed_cases'],
    wheel_sha256=wheel['wheel_sha256']), indent=2))
