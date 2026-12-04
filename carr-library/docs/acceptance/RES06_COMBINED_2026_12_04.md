# RES-06 — combined source requalification, 2026-12-04

CI-only evidence checkpoint; not a new product implementation or release verdict.

- Integrated source base: `7b6c0c7e77630542afa0155fd1d9b34d8c10359d`.
- #1878 merge `d0f780cbe0eba786b11ba18229908fca9391a3af`: [exact candidate job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47273901769/job/144863984203), 862 passed, zero failed/skipped; all ten actual Qwen/Piper phases PASS.
- #1887 merge `7b6c0c7e77630542afa0155fd1d9b34d8c10359d`: [exact candidate job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47280719729/job/144865367819), 858 passed, zero failed/skipped; all ten actual Qwen/Piper phases PASS.
- Verified five exact candidate blobs in the combined base: production.py `532d5ac3174e93c9f322544fe0ec1ad1344d1567`, render_receipt.py `ad1b3426edb83e9d06b7464b528918e41fc7e8ae`, test_res06_review_voice_binding.py `4abd2df0585e1a927178b8b4495c433583f0fd05`, llm.py `5875c39a0ba0e9b9dcd6727d6d8d53826943e9d1`, test_res06_json_object_planning.py `fbfebcff6f2082eeaf222e4a69f6fba101ebbdb9`.

Run the existing workflow `.github/workflows/res06-real-piper-director.yml` without changes. Expected selected-suite count if no further collection changes: 874, not an observed result. From carr-library:

```sh
python -B scripts/ci_check.py --jobs 2 tests/assistant/test_res06_local_director_piper.py tests/assistant/test_res06_registered_profile_handoff.py tests/assistant/test_res06_json_object_planning.py tests/assistant/test_res06_local_step_schema.py tests/assistant/test_res06_bound_parser_language.py tests/assistant/test_res06_editable_source_authority.py tests/assistant/test_res06_review_voice_binding.py tests/audio/test_project_backup.py
```

Actual local model pins: Qwen2.5-7B-Instruct Q4_K_M GGUF at revision 293ca9a10157b0e5fc5cb32af8b636a88bede891, llama.cpp b6000, context 4096, CPU threads 2, GPU layers 0, temperature 0, seed 42, n_predict 512. Public Piper fixtures. No human recordings, cloud synthesis, final app compilation/install, or private assets.

Combined run NOT_RUN at creation; previous candidate passes do not certify the combined revision. Registered real OmniVoice production, listening, physical keyboard and NVDA NOT_RUN. #1844 remains a separate dependency; do not infer CPU performance or commercial rights from Piper evidence.
