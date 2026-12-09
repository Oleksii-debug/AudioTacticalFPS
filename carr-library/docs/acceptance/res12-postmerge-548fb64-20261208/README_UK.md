# RES-12 / План 7: звірка приймання після №3253, 2026-12-08

**DONE — приймання інтегрованого компонента; IN_PROGRESS — весь план 7.** Докази належать source SHA `548fb6488c2c2183fb92f03de697784b21f2afe8`, а не новішій композиції або фінальній інсталяції.

- [Windows job 147281263958](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48008753917/job/147281263958), artifact 16145461953.
- [Linux job 147281264335](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48008753917/job/147281264335), artifact 16144097681.
- [Інтеграція та докази №3253](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3253#issuecomment-7510744055).
- Чотири виклики `python scripts/ci_check.py --jobs 2` на кожній ОС. Незалежно витягнуто рядки `PASS: tests/…: junit_passed=N, failed=N, skipped=N, pytest_exit=N`, відсортовано за шляхом; усі 58 унікальних помодульних записів збіглися за всіма чотирма числовими полями. На кожній ОС 1567 PASS, 0 FAIL, 0 SKIP, усі pytest exit=0. Це зіставлення агрегатів, не твердження про ідентичність кожного тестового node ID.
- Windows native JSON: 98 EN + 98 UK, PASS. Реальні native wx events, Ctrl+S і deferred Close; фізична клавіатура, NVDA, installed package не прийняті.

## Межі плану 7

| Сфера | Підтверджений контракт | Що лишається |
|---|---|---|
| Save All | 46 основних, 12 receipt delivery, 10 cross-draft reentry, 45 revision, інші модулі нижче; обидва native мовні прогони | фізична клавіатура, NVDA, автозбереження з усіма реальними редакторами |
| Імпорт | 15 SQLite death/error випадків: ordinary, streamed, file-pdf, до/після commit, superseded; 51 publication recovery; 42 commit ack | реальна фізична втрата живлення, різнорідний реальний корпус |
| OCR | 95 canonical checkpoint + 100 TXT source checkpoint; перевірки ідентичності й формату, не оцінка якості OCR | окремий прогін справжнього OCR з усіма межами відмов і повторів |
| Аудіо | 53 scan cleanup, 59 restore tree integrity, 5 snapshot restore route, 18 unified audio backup | реальний інференс на кожній межі збою, перерваний експорт з усіма форматами |
| ASR | 72 backup, 13 converted ASR: queued/completed, direct/protected, hash/profile/frame/rate/channel/bit corruption, Stop, replacement | реальний ASR інференс і відновлення на всіх межах збою |
| Переклад | 3 structured backup: offline export, metadata/workspace mismatch; incremental restore пасивного завершеного перекладу | реальний інференс на кожній межі, скасування і перезапуск, зовнішні права/згода |
| Захищений обмін і граф | 4 all typed real library graph (direct/protected); 37 component graph, 113 portable sync; конфлікти pack/encrypt/decrypt/unpack/publish, пошкодження envelope, wrong password; 24 historical roundtrip | повний перелік усіх неактивних дозволів після відновлення на реальних інтегрованих провайдерах |
| Інкрементний backup | 39, включно з чотирма actual process death межами chunk-before/chunk/descriptor/head; повторний SHA перевіреного об'єкта навіть при однакових розмірі й timestamp | фізична втрата живлення і фізичне вичерпання диска |

## Цілісність інтегрованого компонента

На наступнику `8e2be4ec5fea1afa8b04353fc65c42b2f4865ca2` (27 наступних комітів) звірено Git blob SHA усіх трьох файлів №3253 із перевіреним source:

| Файл | Ідентичний Git blob SHA |
|---|---|
| src/carr_library/operations/broker.py | df31be76ba2bde1f517c017b388ef84a88e834c7 |
| src/carr_library/operations/facade.py | 4a0743fbf8a794e2ad099807b07cc456f6d581d7 |
| tests/audio/test_res12_restore_scan_cleanup.py | 6d38e0035c30408cb796ba39b1194dfa4ee1923a |

[Порівняння SHA](https://github.com/Oleksii-debug/AudioTacticalFPS/compare/548fb6488c2c2183fb92f03de697784b21f2afe8...8e2be4ec5fea1afa8b04353fc65c42b2f4865ca2). №99 merged у carr-library; №152, №173, №199–202 відкриті до carr-library. Статуси перевірено, повний повторний аудит патчів NOT_RUN.

## Помодульні докази

Шляхи відносні до carr-library/. На кожній ОС окремо; суми не додавати повторно до 1567.

| Модуль | Windows PASS | Linux PASS |
|---|---:|---:|
| tests/audio/test_res12_restore_scan_cleanup.py | 53 | 53 |
| tests/audio/test_res12_restore_tree_integrity.py | 59 | 59 |
| tests/audio/test_res12_snapshot_restore_route.py | 5 | 5 |
| tests/ingest/test_large_source_profiles.py | 29 | 29 |
| tests/ingest/test_pipeline.py | 9 | 9 |
| tests/ingest/test_publication_config_compatibility.py | 14 | 14 |
| tests/ingest/test_res10_checkpoint_canonical.py | 95 | 95 |
| tests/ingest/test_res10_txt_checkpoint_source.py | 100 | 100 |
| tests/ingest/test_res12_catalog_commit_ack.py | 42 | 42 |
| tests/ingest/test_res12_catalog_commit_receipt.py | 45 | 45 |
| tests/ingest/test_res12_catalog_commit.py | 72 | 72 |
| tests/ingest/test_res12_catalog_publication_recovery.py | 51 | 51 |
| tests/ingest/test_res12_catalog_publisher_receipt.py | 32 | 32 |
| tests/ingest/test_res12_ingest_journal_owners.py | 23 | 23 |
| tests/ingest/test_res12_post_commit_validation.py | 4 | 4 |
| tests/ingest/test_res12_retained_publisher_readers.py | 3 | 3 |
| tests/ingest/test_res12_retained_verifier_readers.py | 3 | 3 |
| tests/ingest/test_res12_sqlite_commit_death.py | 15 | 15 |
| tests/ingest/test_res12_terminal_receipt.py | 24 | 24 |
| tests/ingest/test_streamed_ingest.py | 10 | 10 |
| tests/storage/test_backup_pending_integration.py | 16 | 16 |
| tests/storage/test_backup_productivity_state.py | 6 | 6 |
| tests/storage/test_backup_reading_state.py | 40 | 40 |
| tests/storage/test_backup_unified_audio.py | 18 | 18 |
| tests/storage/test_complete_pending_backup.py | 2 | 2 |
| tests/storage/test_incremental_backup.py | 39 | 39 |
| tests/storage/test_res12_converted_asr_restore.py | 13 | 13 |
| tests/storage/test_res12_final_pending_recheck.py | 6 | 6 |
| tests/storage/test_res12_historical_roundtrip.py | 24 | 24 |
| tests/storage/test_res12_outer_transaction_owners.py | 14 | 14 |
| tests/storage/test_res12_pending_restore_route.py | 16 | 16 |
| tests/storage/test_res12_real_complete_graph.py | 4 | 4 |
| tests/storage/test_res12_restore_final_stop.py | 43 | 43 |
| tests/storage/test_res12_revision_savepoint_owners.py | 14 | 14 |
| tests/storage/test_res12_storage_transaction_owners.py | 12 | 12 |
| tests/storage/test_transcription_backup.py | 72 | 72 |
| tests/storage/test_translation_structure_backup.py | 3 | 3 |
| tests/storage/test_voice_backup_catalog_admission.py | 22 | 22 |
| tests/storage/test_voice_backup_native_graph.py | 5 | 5 |
| tests/sync/test_res12_portable_component_graph.py | 37 | 37 |
| tests/ui/test_audio_studio.py | 66 | 66 |
| tests/ui/test_desktop_evidence_jobs.py | 20 | 20 |
| tests/ui/test_evidence_draft_recovery.py | 26 | 26 |
| tests/ui/test_managed_playback_queue.py | 20 | 20 |
| tests/ui/test_narration_editor.py | 22 | 22 |
| tests/ui/test_portable_sync.py | 113 | 113 |
| tests/ui/test_productivity.py | 35 | 35 |
| tests/ui/test_res12_cross_draft_reentry.py | 10 | 10 |
| tests/ui/test_res12_dirty_predicate_boundary.py | 8 | 8 |
| tests/ui/test_res12_final_stop_dirty_recheck.py | 5 | 5 |
| tests/ui/test_res12_save_admission.py | 14 | 14 |
| tests/ui/test_res12_save_final_probe.py | 5 | 5 |
| tests/ui/test_res12_save_final_stop.py | 7 | 7 |
| tests/ui/test_res12_save_generation.py | 16 | 16 |
| tests/ui/test_res12_save_revision.py | 45 | 45 |
| tests/ui/test_save_all_current_drafts.py | 3 | 3 |
| tests/ui/test_save_all_receipt_delivery.py | 12 | 12 |
| tests/ui/test_save_all.py | 46 | 46 |

**NOT_RUN у цьому прогоні аудиту:** локальний production pytest (Git DNS error 128), новий native/real model inference, слухова оцінка, фізична клавіатура, NVDA, фінальна збірка та інсталяція. Не створено нового runtime-коду. Перевірені первинні CI-результати не підміняють ці умови.

Наступний незалежний крок: кваліфікувати реальну операцію з відмовою після публікації й перед квитанцією для ASR/перекладу/аудіорендеру, не повторюючи вже прийнятий SQLite import contract.
