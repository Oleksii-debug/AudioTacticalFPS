# RES-04: повторне приймання після злиття, 08.12.2026

**DONE (лише Windows source qualification):** точна інтегрована ревізія `fabf791657f1e8b1630b5db0856ed810d0b2b19c`, PR [#3393](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3393). [Первинний job 147699292144](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48128874193/job/147699292144) завершився success, 110 різних strict-модулів, 7122 PASS, 0 FAIL, 0 SKIP, усі pytest exit 0. [Артефакт 16200458425](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48128874193/artifacts/16200458425), 115530 байтів, серверний SHA-256 `2ba718c89271a45ce29d00235c94fa4ffbe819c1f7d8cbc0ada102f879e6b5fd`; метадані перевірено, сам ZIP не завантажувався. Це повтор, не додається до 7122 результатів донорського запуску. Windows pinned FFmpeg 9.1, архів SHA-256 `f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48`; source workflow blob `9d14bc5d9215a4fbd47c196ead5cd5d9c7d87f84`.

## Окремі фактичні маршрути

- Сім частот 8000, 16000, 22050, 24000, 44100, 48000, 96000 × три операції: редагування/undo/reopen, експорт WAV, експорт MP3; 6 базових + 5 + 5 + 5 = 21 PASS, усі в таблиці нижче. MP3 selection використовує канонічний WAV для timeline; не є твердженням про точність декодування MP3.
- Реальний Piper: журнал 18:53:10–18:53:37 UTC: real_three_speaker_bilingual_render, completed_render_reuse, selective_real_speech_rerender, backup_restore_and_cache_reuse — PASS, підсумок Real Piper Studio qualification: PASS. Це синтез, не клонування або слухова оцінка.
- Нативні wx-контроли: 152 перевірки ефектів, 36 EN і 36 UK пресетів, clip modal edit/move/duration/remove/preview/copy/cut/paste/split/join/consolidate/crossfade/cancel PASS. Окремо від pytest. Нативний файловий picker NOT_RUN.
- Запис: реальний owned synthetic FFmpeg input, нативні Start/Pause/Resume/Stop/Cancel/Escape, два точні суміжні PCM діапазони, очищення незавершеного запису й звільнення резервування пристрою PASS. Не фізичний мікрофон. Доставлені monitoring frames не доводять чутність.
- Дельта до `3826bbd93a691a45341bab13b3aed8a45792c3e6`: 15 комітів / 14 змінених шляхів, серед них audio/media_conversion.py, audio/piper_module_worker.py, ui/command_registry.py, ui/keyboard_labels.py та ui/keyboard_settings.py. Тому PASS не переноситься автоматично. [Compare](https://github.com/Oleksii-debug/AudioTacticalFPS/compare/fabf791657f1e8b1630b5db0856ed810d0b2b19c...3826bbd93a691a45341bab13b3aed8a45792c3e6). Контрольна гілка `resonance/res04-product-postmerge-3826bbd` створена для повтору незмінного workflow; [Run 48140314843](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48140314843) — IN_PROGRESS на момент запису.

## Відтворюваний контроль

З каталогу carr-library, із підготовленим та перевіреним FFmpeg і залежностями за workflow. Команди з первинного журналу (PowerShell Tee-Object вилучено тільки з тексту команд):

```text
python scripts/ci_check.py --jobs 2 tests/packaging/test_native_effects_probe_origin.py tests/audio/test_studio_clip_output_settings.py tests/audio/test_res03_clip_scope.py tests/audio/test_recording_native_input.py tests/audio/test_res04_dshow_inventory_authority.py tests/audio/test_res04_strict_completion_stop.py tests/audio/test_project_backup.py tests/audio/test_clips.py tests/audio/test_res04_clip_directive_fields.py tests/audio/test_res04_clipboard_scope.py tests/audio/test_res04_implicit_clip_identity.py tests/audio/test_res04_monitor_header_bound.py tests/audio/test_recording_monitor.py tests/audio/test_res04_monitor_acquisition.py tests/ui/test_audio_clips.py tests/ui/test_res04_managed_controller_roundtrip.py tests/ui/test_res04_controller_save_admission.py tests/audio/test_res04_managed_admission.py tests/ui/test_res04_external_save_boundary.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res04_denoise_alignment.py tests/audio/test_res04_limiter_file_native.py tests/audio/test_res04_master_blend.py tests/audio/test_res04_master_delayed_blend.py tests/audio/test_res04_short_voice_resample.py tests/audio/test_res04_dsp_cache_convergence.py tests/audio/test_res12_cache_native_stamps.py tests/audio/test_res12_cache_final_digest.py tests/audio/test_master_cache_loudness.py tests/audio/test_res04_scene_native.py tests/audio/test_res04_positioned_ducking_native.py tests/audio/test_res04_loudness_measurement.py tests/audio/test_res04_retained_lra.py tests/audio/test_res04_loudness_calibration.py
python scripts/ci_check.py --jobs 2 tests/audio/test_effect_editing.py tests/audio/test_master_effects.py tests/audio/test_extended_effects.py tests/audio/test_res04_effect_placement.py tests/audio/test_res04_dynamics_native.py tests/audio/test_res04_spatial_native.py tests/audio/test_res04_spatial_measured.py tests/audio/test_res04_spatial_presets.py tests/audio/test_res04_builtin_presets.py tests/audio/test_res04_voice_distance_native.py tests/ui/test_res04_effect_draft_replay.py tests/ui/test_res04_effect_editor_admission.py tests/ui/test_audio_effect_editing.py
python scripts/ci_check.py --jobs 2 tests/audio/test_recording.py tests/audio/test_recording_controls.py tests/audio/test_recording_completion.py tests/audio/test_res04_recording_boundaries.py tests/audio/test_res04_recording_publication.py tests/audio/test_res04_recording_reopen.py tests/storage/test_res04_recording_snapshot_boundaries.py tests/ui/test_recording_dialog.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res04_studio_pcm_reopen.py tests/audio/test_res04_scene_export_admission.py tests/audio/test_res04_scene_boundaries_native.py tests/audio/test_player.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res04_consolidation_inventory_stop.py tests/audio/test_res04_consolidation_settlement.py tests/audio/test_clip_consolidation.py tests/audio/test_res04_consolidation_receipt_bounds.py tests/audio/test_clip_render.py tests/audio/test_res04_silent_sidechain_master_matrix.py tests/audio/test_res04_clip_admission.py tests/audio/test_res04_clip_line_boundaries.py tests/audio/test_res04_crossfade_native.py tests/audio/test_clip_crossfade.py tests/audio/test_clip_crossfade_render.py tests/audio/test_res04_mix_admission.py tests/audio/test_res04_mix_cancellation.py tests/audio/test_res04_master_admission.py tests/audio/test_res04_pcm_partitions.py tests/test_res03_assembly_preflight.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res04_positioned_eof_native.py tests/audio/test_res04_book_export_unicode.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res04_dry_music_stem.py tests/audio/test_res04_positioned_music_fades.py tests/audio/test_res04_scene_native_matrix.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res04_progress_stream.py tests/audio/test_res04_scene_signal.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res04_budget_guard.py tests/audio/test_res04_book_provenance_inventory.py tests/audio/test_res04_completed_output_set.py tests/audio/test_res04_output_inventory.py tests/audio/test_res04_stage_output_set.py tests/audio/test_res04_encoded_receipt_matrix.py tests/audio/test_res04_retained_quarantine.py tests/audio/test_res03_measured_mapping_cancel.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res08_lossless_source_frames.py tests/audio/test_res08_short_lossless_resampling.py tests/audio/test_res08_converter_owner_roundtrip.py tests/audio/test_res08_aiff_short_extent.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res08_aac_mov_timescale.py tests/audio/test_res08_aac_cache_upgrade.py tests/audio/test_res08_aac_timescale.py tests/audio/test_res04_mp3_gapless.py tests/audio/test_res04_mp3_boundary.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res04_capture_settlement_boundary.py tests/audio/test_res04_monitor_cancel.py tests/audio/test_res04_effect_admission.py tests/audio/test_res04_voice_admission.py tests/audio/test_res04_stem_publication_authority.py
python scripts/ci_check.py --jobs 2 tests/audio/test_res04_mixer_signal.py tests/audio/test_res04_neutral_timing.py tests/audio/test_res04_role_render_replay.py tests/audio/test_res04_role_replay_edit_grid.py tests/audio/test_res04_role_replay_wav_grid.py tests/audio/test_res04_role_replay_mp3_grid.py tests/audio/test_res04_short_fixed_effects.py
```

| Модуль | PASS | FAIL | SKIP | Exit | Секунд |
|---|---:|---:|---:|---:|---:|
| tests/packaging/test_native_effects_probe_origin.py | 27 | 0 | 0 | 0 | 1.52 |
| tests/audio/test_res03_clip_scope.py | 34 | 0 | 0 | 0 | 1.23 |
| tests/audio/test_studio_clip_output_settings.py | 17 | 0 | 0 | 0 | 5.44 |
| tests/audio/test_res04_dshow_inventory_authority.py | 16 | 0 | 0 | 0 | 0.83 |
| tests/audio/test_recording_native_input.py | 10 | 0 | 0 | 0 | 5.42 |
| tests/audio/test_project_backup.py | 34 | 0 | 0 | 0 | 15.67 |
| tests/audio/test_res04_strict_completion_stop.py | 104 | 0 | 0 | 0 | 41.37 |
| tests/audio/test_res04_clip_directive_fields.py | 25 | 0 | 0 | 0 | 0.86 |
| tests/audio/test_res04_clipboard_scope.py | 18 | 0 | 0 | 0 | 4.69 |
| tests/audio/test_res04_implicit_clip_identity.py | 37 | 0 | 0 | 0 | 6.47 |
| tests/audio/test_res04_monitor_header_bound.py | 77 | 0 | 0 | 0 | 1.01 |
| tests/audio/test_recording_monitor.py | 36 | 0 | 0 | 0 | 1.88 |
| tests/audio/test_res04_monitor_acquisition.py | 14 | 0 | 0 | 0 | 0.94 |
| tests/ui/test_audio_clips.py | 9 | 0 | 0 | 0 | 4.16 |
| tests/ui/test_res04_managed_controller_roundtrip.py | 5 | 0 | 0 | 0 | 1.42 |
| tests/ui/test_res04_controller_save_admission.py | 15 | 0 | 0 | 0 | 1.03 |
| tests/audio/test_res04_managed_admission.py | 19 | 0 | 0 | 0 | 1.56 |
| tests/ui/test_res04_external_save_boundary.py | 7 | 0 | 0 | 0 | 0.91 |
| tests/audio/test_clips.py | 162 | 0 | 0 | 0 | 53.36 |
| tests/audio/test_res04_limiter_file_native.py | 6 | 0 | 0 | 0 | 1.49 |
| tests/audio/test_res04_master_blend.py | 224 | 0 | 0 | 0 | 25.67 |
| tests/audio/test_res04_denoise_alignment.py | 219 | 0 | 0 | 0 | 57.62 |
| tests/audio/test_res04_master_delayed_blend.py | 252 | 0 | 0 | 0 | 57.28 |
| tests/audio/test_res04_short_voice_resample.py | 241 | 0 | 0 | 0 | 48.91 |
| tests/audio/test_res12_cache_native_stamps.py | 5 | 0 | 0 | 0 | 1.23 |
| tests/audio/test_res12_cache_final_digest.py | 8 | 0 | 0 | 0 | 1.61 |
| tests/audio/test_master_cache_loudness.py | 2 | 0 | 0 | 0 | 3.89 |
| tests/audio/test_res04_dsp_cache_convergence.py | 3 | 0 | 0 | 0 | 34.36 |
| tests/audio/test_res04_scene_native.py | 11 | 0 | 0 | 0 | 12.20 |
| tests/audio/test_res04_positioned_ducking_native.py | 12 | 0 | 0 | 0 | 9.28 |
| tests/audio/test_res04_retained_lra.py | 39 | 0 | 0 | 0 | 0.88 |
| tests/audio/test_res04_loudness_measurement.py | 71 | 0 | 0 | 0 | 7.69 |
| tests/audio/test_res04_loudness_calibration.py | 98 | 0 | 0 | 0 | 64.98 |
| tests/audio/test_effect_editing.py | 34 | 0 | 0 | 0 | 1.02 |
| tests/audio/test_extended_effects.py | 59 | 0 | 0 | 0 | 11.36 |
| tests/audio/test_res04_effect_placement.py | 10 | 0 | 0 | 0 | 0.95 |
| tests/audio/test_res04_dynamics_native.py | 28 | 0 | 0 | 0 | 7.25 |
| tests/audio/test_res04_spatial_native.py | 27 | 0 | 0 | 0 | 2.23 |
| tests/audio/test_res04_spatial_measured.py | 21 | 0 | 0 | 0 | 3.39 |
| tests/audio/test_res04_spatial_presets.py | 24 | 0 | 0 | 0 | 15.38 |
| tests/audio/test_res04_builtin_presets.py | 9 | 0 | 0 | 0 | 0.88 |
| tests/audio/test_master_effects.py | 43 | 0 | 0 | 0 | 50.09 |
| tests/ui/test_res04_effect_draft_replay.py | 6 | 0 | 0 | 0 | 0.80 |
| tests/ui/test_res04_effect_editor_admission.py | 23 | 0 | 0 | 0 | 0.97 |
| tests/ui/test_audio_effect_editing.py | 19 | 0 | 0 | 0 | 2.95 |
| tests/audio/test_res04_voice_distance_native.py | 56 | 0 | 0 | 0 | 14.95 |
| tests/audio/test_recording_controls.py | 36 | 0 | 0 | 0 | 47.17 |
| tests/audio/test_recording_completion.py | 27 | 0 | 0 | 0 | 0.91 |
| tests/audio/test_res04_recording_boundaries.py | 38 | 0 | 0 | 0 | 2.38 |
| tests/audio/test_recording.py | 41 | 0 | 0 | 0 | 70.94 |
| tests/audio/test_res04_recording_publication.py | 192 | 0 | 0 | 0 | 40.06 |
| tests/storage/test_res04_recording_snapshot_boundaries.py | 7 | 0 | 0 | 0 | 1.06 |
| tests/audio/test_res04_recording_reopen.py | 267 | 0 | 0 | 0 | 22.62 |
| tests/ui/test_recording_dialog.py | 26 | 0 | 0 | 0 | 2.06 |
| tests/audio/test_res04_scene_export_admission.py | 13 | 0 | 0 | 0 | 0.97 |
| tests/audio/test_res04_studio_pcm_reopen.py | 10 | 0 | 0 | 0 | 10.41 |
| tests/audio/test_player.py | 37 | 0 | 0 | 0 | 2.80 |
| tests/audio/test_res04_scene_boundaries_native.py | 84 | 0 | 0 | 0 | 15.39 |
| tests/audio/test_res04_consolidation_inventory_stop.py | 40 | 0 | 0 | 0 | 1.08 |
| tests/audio/test_res04_consolidation_settlement.py | 364 | 0 | 0 | 0 | 41.99 |
| tests/audio/test_res04_consolidation_receipt_bounds.py | 33 | 0 | 0 | 0 | 0.76 |
| tests/audio/test_clip_consolidation.py | 44 | 0 | 0 | 0 | 64.09 |
| tests/audio/test_res04_silent_sidechain_master_matrix.py | 140 | 0 | 0 | 0 | 37.19 |
| tests/audio/test_res04_clip_admission.py | 40 | 0 | 0 | 0 | 2.08 |
| tests/audio/test_clip_render.py | 20 | 0 | 0 | 0 | 64.75 |
| tests/audio/test_res04_crossfade_native.py | 15 | 0 | 0 | 0 | 6.88 |
| tests/audio/test_res04_clip_line_boundaries.py | 54 | 0 | 0 | 0 | 10.73 |
| tests/audio/test_clip_crossfade.py | 56 | 0 | 0 | 0 | 5.53 |
| tests/audio/test_res04_mix_admission.py | 21 | 0 | 0 | 0 | 1.55 |
| tests/audio/test_res04_mix_cancellation.py | 17 | 0 | 0 | 0 | 1.89 |
| tests/audio/test_res04_master_admission.py | 31 | 0 | 0 | 0 | 5.12 |
| tests/audio/test_res04_pcm_partitions.py | 48 | 0 | 0 | 0 | 2.94 |
| tests/audio/test_clip_crossfade_render.py | 2 | 0 | 0 | 0 | 28.19 |
| tests/test_res03_assembly_preflight.py | 241 | 0 | 0 | 0 | 19.75 |
| tests/audio/test_res04_book_export_unicode.py | 17 | 0 | 0 | 0 | 1.23 |
| tests/audio/test_res04_positioned_eof_native.py | 432 | 0 | 0 | 0 | 68.92 |
| tests/audio/test_res04_dry_music_stem.py | 35 | 0 | 0 | 0 | 4.86 |
| tests/audio/test_res04_scene_native_matrix.py | 217 | 0 | 0 | 0 | 59.66 |
| tests/audio/test_res04_positioned_music_fades.py | 231 | 0 | 0 | 0 | 65.27 |
| tests/audio/test_res04_progress_stream.py | 18 | 0 | 0 | 0 | 1.31 |
| tests/audio/test_res04_scene_signal.py | 5 | 0 | 0 | 0 | 4.67 |
| tests/audio/test_res04_budget_guard.py | 20 | 0 | 0 | 0 | 0.81 |
| tests/audio/test_res04_book_provenance_inventory.py | 63 | 0 | 0 | 0 | 9.44 |
| tests/audio/test_res04_output_inventory.py | 51 | 0 | 0 | 0 | 6.33 |
| tests/audio/test_res04_completed_output_set.py | 100 | 0 | 0 | 0 | 24.58 |
| tests/audio/test_res04_stage_output_set.py | 105 | 0 | 0 | 0 | 21.30 |
| tests/audio/test_res04_retained_quarantine.py | 6 | 0 | 0 | 0 | 45.81 |
| tests/audio/test_res03_measured_mapping_cancel.py | 8 | 0 | 0 | 0 | 1.27 |
| tests/audio/test_res04_encoded_receipt_matrix.py | 304 | 0 | 0 | 0 | 155.92 |
| tests/audio/test_res08_lossless_source_frames.py | 229 | 0 | 0 | 0 | 39.17 |
| tests/audio/test_res08_short_lossless_resampling.py | 250 | 0 | 0 | 0 | 49.67 |
| tests/audio/test_res08_aiff_short_extent.py | 19 | 0 | 0 | 0 | 16.36 |
| tests/audio/test_res08_converter_owner_roundtrip.py | 55 | 0 | 0 | 0 | 39.92 |
| tests/audio/test_res08_aac_mov_timescale.py | 200 | 0 | 0 | 0 | 55.61 |
| tests/audio/test_res08_aac_timescale.py | 22 | 0 | 0 | 0 | 0.83 |
| tests/audio/test_res08_aac_cache_upgrade.py | 5 | 0 | 0 | 0 | 58.12 |
| tests/audio/test_res04_mp3_boundary.py | 186 | 0 | 0 | 0 | 29.55 |
| tests/audio/test_res04_mp3_gapless.py | 39 | 0 | 0 | 0 | 56.22 |
| tests/audio/test_res04_monitor_cancel.py | 14 | 0 | 0 | 0 | 1.02 |
| tests/audio/test_res04_capture_settlement_boundary.py | 64 | 0 | 0 | 0 | 1.86 |
| tests/audio/test_res04_effect_admission.py | 31 | 0 | 0 | 0 | 0.89 |
| tests/audio/test_res04_voice_admission.py | 16 | 0 | 0 | 0 | 1.33 |
| tests/audio/test_res04_stem_publication_authority.py | 15 | 0 | 0 | 0 | 21.39 |
| tests/audio/test_res04_mixer_signal.py | 1 | 0 | 0 | 0 | 2.66 |
| tests/audio/test_res04_neutral_timing.py | 67 | 0 | 0 | 0 | 22.89 |
| tests/audio/test_res04_role_render_replay.py | 6 | 0 | 0 | 0 | 385.16 |
| tests/audio/test_res04_role_replay_edit_grid.py | 5 | 0 | 0 | 0 | 552.70 |
| tests/audio/test_res04_role_replay_wav_grid.py | 5 | 0 | 0 | 0 | 203.41 |
| tests/audio/test_res04_short_fixed_effects.py | 116 | 0 | 0 | 0 | 33.20 |
| tests/audio/test_res04_role_replay_mp3_grid.py | 5 | 0 | 0 | 0 | 183.03 |

## Ручні критерії, які залишаються NOT_RUN

Використовувати після дозволу на приймання конкретного Windows-кандидата, не встановлювати фінальний застосунок за цим документом. Не змінювати налаштування NVDA користувача; тестова бібліотека окрема, локальні дозволені записи не завантажувати до GitHub. Для кожної перевірки записати SHA кандидата, версії Windows/FFmpeg/NVDA, локальну конфігурацію пристроїв, кроки, фактичний результат, а також FAIL/NOT_RUN та причину. Чутність, фактичне озвучення NVDA та вимірювання окремими полями.

1. Відкрити Local microphone recording. Tab/Shift+Tab, стрілки та Space/Enter; Refresh microphones, явний вибір входу, Start; без вибору Start недоступна. Перевірити дві доступні фізичні конфігурації, якщо наявні; інакше друга NOT_RUN. Для кожної доступної частоти 48000/44100/24000/16000 і Mono/Stereo, якщо підтримуються пристроєм, записати коротку дозволену фразу. Зберегти фактичні параметри WAV, ненульовий PCM і результат прослуховування.
2. Pause, дочекатися закриття входу, Resume, Stop and save recording; пауза не входить у PCM, обидва фрагменти чутні. Cancel unfinished recording і Escape під час запису: неповний дубль не з'явився у Saved recordings, попередній дубль збережений, ресурс звільнений.
3. Enable dry microphone monitoring — вимкнений за замовчуванням; перевірити явно обраний вихід із навушниками, чутність і за можливості виміряну затримку (200 мс — межа черги, не вимір затримки пристрою). Перевірити відключення виходу/входу без втрати вже збереженого дубля та без неконтрольованого повторного відкриття.
4. На окремій сцені з двома репліками, фоном, музикою та реакцією пройти кліпи, обрізання, переміщення, фейди й кросфейд. Для кожного наявного ефекту — EQ, gate, noise suppression, compressor, expander, limiter, de-esser, delay/echo/reverb/chorus, pitch, stereo width, pan, near/far/telephone — налаштувати значення, порівняти dry/wet на слух і перевірити повторне відкриття. Перевірити власний preset, його завантаження і скасування picker.
5. Змінити, обійти, видалити ефект, Undo/Redo, Ctrl+S, reopen, master+stems WAV та MP3, повторне відкриття в плеєрі. Окремо зафіксувати LUFS/dBTP, кадри, канали та стишення музики. Не прирівнювати прослуховування одного синтетичного матеріалу до професійної якості.
6. Повторити клавіатурний маршрут EN і UK з реальним NVDA: назва/роль/стан контролю, фокус, повідомлення Start/Pause/Resume/Stop/Cancel, помилка, прогрес, повернення фокуса. Не використовувати синтетичний observer замість фактичної мовленнєвої квитанції.

Критерій повного DONE напряму 4 залишається відкритим: фізичні пристрої, слухова якість, справжнє озвучення NVDA, незалежне приймання фінального кандидата та права на поставку. Ніякого нового build/install або виробничого DSP-патча в цьому записі.
