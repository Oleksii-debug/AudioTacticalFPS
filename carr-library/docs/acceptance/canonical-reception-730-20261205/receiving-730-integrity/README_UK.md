# DONE: перевірка зібраної версії 730934e4

Точна локальна зафіксована версія: `730934e44f4761453443677a36336aaf78c03c84`, дерево `224082dc8c809abe743ec5d81e7487f2470bbab2`.
Це перевірка приймальної збірки перед публікацією; віддалене походження цього локального commit не заявляється.

## Фактично виконано

- SOURCE: **4451 унікальних випадків** у65 повних модулях підтверджено поєднанням59 початкових успішних модулів та успішного повтору6 повних модулів; сума часу двох фактичних процесів 191.950695 с.
- INSTALLED: ті самі 65 повних модулів, **4451 PASS / 0 FAIL / 0 SKIP**, exit0; 191.975032 с.
- Кожен із 65 дочірніх процесів установленого прогону підтвердив точні байти всіх **482 Python-файлів** власного встановленого пакета.
- Повні інвентарі вихідних даних до/після обох прогонів однакові й відповідають зафіксованій версії. Робоче дерево залишилося чистим.
- INSTALLED запущено один раз. Для SOURCE повний список65 запущено один раз, після чого повторено тільки6 модулів із фактичною проблемою тестового середовища. Кількість випадків виміряна з JUnit-результатів; історичне число4387 не підставлялося.

## Початковий збій тестового середовища збережено

Перший SOURCE-прогін завершився FAIL/exit1: 4036 PASS, 0 невдалих тестів, 410 повідомлень SKIP,59 успішних та6 неприйнятих модулів за 178.579605 с. У власному свіжому venv пропущено залежність NumPy під час підготовки; ізольований find_spec підтвердив її відсутність. Шість модулів використовували pytest.importorskip('numpy'), а суворий штатний runner правильно відхилив неповне виконання. Один SKIP стосується колекції цілого модуля й не рахується одним майбутнім тестом.

Проєкт і його workflow оголошують numpy==2.3.5. До вузького каталогу залежностей тільки для читання додано лише вже наявні numpy, numpy.libs та numpy-2.3.5.dist-info із primary runtime; версія й фактичний шлях імпорту зафіксовані в numpy-dependency-repair.json. Жодного guard або fixture не змінено.

Повторено тільки6 повних модулів: 582 PASS/0FAIL/0SKIP,exit0 за 13.371090 с. `source-combined.json` зберігає початковий FAIL, окремий повтор та фінальний список65 без подвійного зарахування. Фактичних PASS-повідомлень у двох SOURCE-процесах 4618; 167 з них належать випадкам, що вже проходили в початково неприйнятих модулях. Композиції не присвоєно вигаданий exit0: її returncode=null, фактичні коди процесів [1,0].

## Пакет та ізоляція

Свіже wheel збудовано один раз зі знімка Git саме цієї версії. Стандартний `source_wheel.verify_application_wheel` перевірив **554 файли пакета / 482 Python-файли**. Збережена копія повторно перевірена без перебудови або нового запуску тестів.

Файл: `/workspace/scratch/65d05310cdc5/installed-730934e4-qualification/dist/universal_research_library-0.2.0.dev3-py3-none-any.whl`.
Розмір: 2816876 байтів.
SHA256: `5a89fb2c3af413d5848a5036ebb9ba63160680f527fdb3a8b6100e952edfdf6b`.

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
| `tests/ingest/test_res12_catalog_acknowledgement.py` | 40 | 40 |
| `tests/ingest/test_res12_catalog_commit.py` | 72 | 72 |
| `tests/ingest/test_res12_catalog_postcheck.py` | 12 | 12 |
| `tests/ingest/test_res12_catalog_commit_receipt.py` | 45 | 45 |
| `tests/ingest/test_res12_catalog_publication_recovery.py` | 51 | 51 |
| `tests/ingest/test_res12_post_commit_validation.py` | 4 | 4 |
| `tests/ingest/test_res12_retained_verifier_readers.py` | 3 | 3 |
| `tests/ingest/test_res12_catalog_publisher_receipt.py` | 32 | 32 |
| `tests/ingest/test_res12_catalog_commit_ack.py` | 42 | 42 |
| `tests/ingest/test_res12_terminal_receipt.py` | 24 | 24 |
| `tests/ingest/test_res12_ingest_journal_owners.py` | 23 | 23 |
| `tests/ingest/test_streamed_ingest.py` | 10 | 10 |
| `tests/ingest/test_res12_sqlite_commit_death.py` | 15 | 15 |
| `tests/ingest/test_terminal_replay_registration.py` | 16 | 16 |
| `tests/ingest/test_application_atomic_gate.py` | 1 | 1 |
| `tests/ingest/test_pipeline.py` | 9 | 9 |
| `tests/ingest/test_import_replay_identity.py` | 24 | 24 |
| `tests/ingest/test_large_source_profiles.py` | 29 | 29 |
| `tests/ingest/test_canonical_publication_binding.py` | 6 | 6 |
| `tests/ingest/test_res10_txt_checkpoint_source.py` | 100 | 100 |
| `tests/ingest/test_res10_checkpoint_canonical.py` | 78 | 78 |
| `tests/ingest/test_txt_replay_registration.py` | 5 | 5 |
| `tests/storage/test_res12_storage_transaction_owners.py` | 12 | 12 |
| `tests/storage/test_revisions.py` | 5 | 5 |
| `tests/storage/test_res12_revision_savepoint_owners.py` | 14 | 14 |
| `tests/ingest/test_worker_publication_boundary.py` | 40 | 40 |
| `tests/ingest/test_publication_config_compatibility.py` | 14 | 14 |
| `tests/storage/test_res12_outer_transaction_owners.py` | 14 | 14 |
| `tests/audio/test_openvoice_direct_semantics.py` | 84 | 84 |
| `tests/audio/test_res01_direct_stage_authority.py` | 43 | 43 |
| `tests/audio/test_openvoice_npz_dispatch.py` | 316 | 316 |
| `tests/audio/test_openvoice_reference_signal.py` | 115 | 115 |
| `tests/audio/test_openvoice_pcm_output.py` | 73 | 73 |
| `tests/audio/test_kx47_voice_profile.py` | 67 | 67 |
| `tests/audio/test_res01_voice_final_admission.py` | 42 | 42 |
| `tests/audio/test_openvoice_cancel.py` | 10 | 10 |
| `tests/audio/test_kx47_input_cancellation.py` | 16 | 16 |
| `tests/audio/test_res01_named_publication.py` | 27 | 27 |
| `tests/audio/test_res01_named_manifest_authority.py` | 64 | 64 |
| `tests/audio/test_openvoice_admission_boundaries.py` | 39 | 39 |
| `tests/audio/test_res01_copy_enrollment.py` | 17 | 17 |
| `tests/audio/test_res01_omnivoice_reference_abi.py` | 6 | 6 |
| `tests/audio/test_voice_profiles.py` | 26 | 26 |
| `tests/audio/test_voiceworkshop_complete_pcm.py` | 50 | 50 |
| `tests/audio/test_voiceworkshop_contour_seal.py` | 21 | 21 |
| `tests/audio/test_res01_ci_scope.py` | 50 | 50 |
| `tests/audio/test_res01_named_openvoice_output_authority.py` | 11 | 11 |
| `tests/packaging/test_installed_bulk_qualification.py` | 27 | 27 |
| `tests/audio/test_res04_consolidation_receipt_bounds.py` | 33 | 33 |
| `tests/audio/test_res08_declared_extent.py` | 40 | 40 |
| `tests/audio/test_res08_matroska_extent.py` | 54 | 54 |
| `tests/audio/test_res08_avi_extent.py` | 9 | 9 |
| `tests/audio/test_media_conversion.py` | 38 | 38 |
| `tests/audio/test_res08_mov_extent.py` | 168 | 168 |
| `tests/audio/test_res08_asf_extent.py` | 672 | 672 |
| `tests/reader/test_res02_capture_original.py` | 27 | 27 |
| `tests/citations/test_text_attestation.py` | 20 | 20 |
| `tests/citations/test_res10_attestation_cancellation.py` | 1403 | 1403 |
| `tests/reader/test_book_source.py` | 21 | 21 |
| `tests/reader/test_reading_desk.py` | 32 | 32 |
| `tests/reader/test_res02_desk_admission.py` | 23 | 23 |
| `tests/reader/test_res02_ordered_selection_snapshot.py` | 17 | 17 |
| `tests/conversion/test_publication_text_identity.py` | 12 | 12 |
| `tests/conversion/test_conversion.py` | 30 | 30 |
| `tests/conversion/test_reading_handoff.py` | 8 | 8 |
