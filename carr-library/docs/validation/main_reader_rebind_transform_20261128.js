/* Pure review-time transformation. No network, filesystem, process or application imports.
   Inputs must be independently authenticated completed collection records.
   This file is not part of the 16-file reader materialization or any workflow. */
(function () {
const POLICY = {
  "schema": "carr.main-reader-rebind-transform-policy/1",
  "baseline_reader_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a",
  "preparation_commit": "b8979a9428e75fbd8254de2181fcd7776e13c4d1",
  "reviewed_application": {
    "commit": "3e7a0c50d117accadd380587a49e0c5a16251a0c",
    "tree": "0fe86b533ad294d8541aa24cf6a544b657ab535f"
  },
  "reader_path": "carr-library/scripts/main_artifact_reader.py",
  "canonical_config_path": "carr-library/scripts/main_artifact_reader.canonical.json",
  "active_config_path": "carr-library/scripts/main_artifact_reader.json",
  "overlay_path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_CANONICAL_20261128.json",
  "wheel_path": "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_CANONICAL_20261128.json",
  "design_path": "carr-library/docs/validation/CANONICAL_MAIN_READER_DESIGN_20261128.json",
  "v3_path": "carr-library/scripts/v3_acceptance_oracles.json",
  "constant_names": [
    "CANONICAL_REVIEWED_BINDINGS",
    "CANONICAL_POPULATIONS",
    "CANONICAL_CENSUS_SHA256",
    "CANONICAL_COLLECTION_RECEIPTS"
  ],
  "masked_reader_sha256": "5911cc1ac5eecc92ca311ee790885dd3ce5e266784597aaff10dc9fb51001708",
  "metadata_max_bytes": 4194304,
  "baseline_files": [
    {
      "path": "carr-library/scripts/main_artifact_reader.py",
      "blob": "a80be7e29d2e86a6c54b41bafc73312dfeb4455e",
      "sha256": "f281191048bf33b521f3b1eb4e1e8f694ae0f8ab4778001363f9e5592cc24a9d"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.canonical.json",
      "blob": "2e4479057f073ea1ff8457b5fa9fa692128318a1",
      "sha256": "4615cb089f7131110c545b00fa8ce9f893f7dfdc06d481b7ff13ac8967829c9e"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.precanonical.json",
      "blob": "6194de9dd6c0a388d95ac0cf66458e0022b4d58b",
      "sha256": "239fd3b8eea67a3b6a8fa6057b0a091088771340ed55ef69399e918f3e75abb6"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_CANONICAL_20261128.json",
      "blob": "4f4b6505bc627df48f8061b4a87f082201113814",
      "sha256": "ae917e65c721afa363dcdb951b9f3ebb476fb2ae9e41526e6ee8cf0c35d8b718"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_CANONICAL_20261128.json",
      "blob": "f5cb714a7b743e68001b05861d7040b3ac65cd1c",
      "sha256": "6c55230b26fd522a1c4dd9f25c85ec73ec94e7053ca911a1ab10efbe6dfa00db"
    },
    {
      "path": "carr-library/docs/validation/CANONICAL_MAIN_READER_DESIGN_20261128.json",
      "blob": "3cb8171817d0a1b6495d63763654a50d956b4d01",
      "sha256": "59fc73d7a72f7b4f5bcb3e30b7495ddec1e028e768a0dd715b3a69b7ddbf1d35"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_014B_20261128.json",
      "blob": "b7331b436522c93d103560f27722f3e356338ea3",
      "sha256": "3dc33e35b53426626df1960c2faaf64565e7c7f6e67b6ea16aa54ff54c1e58b0"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_C31_20261128.json",
      "blob": "3169b604ccb218eff67423bdb5e79d97daf04c86",
      "sha256": "ad84a68828a80f5079dd16a2b21088cd4786ef72fa40c75499aaa6386af403e2"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_F77_20261128.json",
      "blob": "fb893a801f6f008b64136c021bb6ceee779a87f2",
      "sha256": "742ca4f1cb1c2bcd72a660370ba1c2ac10a3297d57fb588e3cbe91e335cf6ae2"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_POST_C31_20261128.json",
      "blob": "721e7c8485677b79fbbed23f40bc3b66046b2027",
      "sha256": "1a52cd6a017356da35f5de7f580704d05b9d7ed97c31de7372884edc09a62b53"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.014b.json",
      "blob": "c7862ffc86b82dd544b0574375ae22c350cb790e",
      "sha256": "a70ca7b50d82a14cf4616fa3b73ea4d589fdb8e5eb96441d87cae226a4e97492"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.c31.json",
      "blob": "85388ec1f08a4e475bc15030df24ef23588c4117",
      "sha256": "a2190e4875a54de2547836a9b58cdb5dba920c1b94c9579f06660d0dc5a5ebfb"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.f77.json",
      "blob": "27ca2bc6233a6c222f4ff1cc49cde9753e4b95eb",
      "sha256": "8be43729889e67c6805eb8cdcf548e630d09052a2f4c329d8782d16f40751029"
    },
    {
      "path": ".github/workflows/carr-main-reader-self-check.yml",
      "blob": "cc21d54e5fe9ce8f7aef9c3c3a41d63f45f53ab6",
      "sha256": "58d0ba8f47e3bdb6f4e9fd654dabbb0cdab4fde4e6c64086fa9f7339bc8e0356"
    },
    {
      "path": ".github/workflows/carr-main-artifact-reader.yml",
      "blob": "d6979b46575c977d7fb8d79bc01970100b1a8b2a",
      "sha256": "9395baa99e66157c576a0f8e2352654e507f541e19457218187b816bab93bc83"
    },
    {
      "path": "carr-library/docs/evidence/canonical-final-selected-census-20261128.json",
      "blob": "c2e678c76900e1953d4a6e2132ec1b528ac4b2c8",
      "sha256": "13dffc4288ab90ac4bdacb3b93dcce60d5a02406f40e30fd75f0d9a1c1a8fc8a"
    },
    {
      "path": "carr-library/docs/evidence/canonical-complete-module-functions-20261128.json",
      "blob": "cbc2a6b6d9204082a039a6c089cbb1b7e05bce61",
      "sha256": "10078ff739b5e7547f741e381eec0bf2ff20fe2450d149a820bec50b34ba4af9"
    },
    {
      "path": "carr-library/docs/evidence/canonical-complete-qualified-functions-20261128.json",
      "blob": "ab0d34b978c327b6379a97d051af7e488607483d",
      "sha256": "a6f1c6a7244f4c5000941dd88bf11b3e926965355099ce476dddeb45db15cd35"
    },
    {
      "path": "carr-library/docs/evidence/canonical-complete-collection-reconciliation-20261128.json",
      "blob": "aa54dd6a06c89660f19ff3abb6109527be817fba",
      "sha256": "d4f233b7d829318163a7220720fa1d0f13dbf6f909fe129319ba41d585ed87b7"
    },
    {
      "path": "carr-library/scripts/v3_acceptance_oracles.json",
      "blob": "5e310a4a3ce5636762dc163b58447f22e7214576",
      "sha256": "b4f7c9158e2fbcd6a33bb2490335d5e16fefbedf2e515c4d497b57c437ca6a96"
    }
  ],
  "materialization_paths": [
    "carr-library/scripts/main_artifact_reader.py",
    "carr-library/scripts/main_artifact_reader.canonical.json",
    "carr-library/scripts/main_artifact_reader.precanonical.json",
    "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_CANONICAL_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_CANONICAL_20261128.json",
    "carr-library/docs/validation/CANONICAL_MAIN_READER_DESIGN_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_014B_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_C31_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_F77_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_POST_C31_20261128.json",
    "carr-library/scripts/main_artifact_reader.014b.json",
    "carr-library/scripts/main_artifact_reader.c31.json",
    "carr-library/scripts/main_artifact_reader.f77.json",
    ".github/workflows/carr-main-reader-self-check.yml",
    ".github/workflows/carr-main-artifact-reader.yml",
    "carr-library/scripts/main_artifact_reader.json"
  ],
  "current_bindings": [
    {
      "path": ".github/workflows/carr-windows.yml",
      "blob": "2122f7a0d126e22bd420966968e01c3279476406",
      "sha256": "60f08a02d03651c757f16677c56c2ec13347c39173795d2e25d80c59e70a51b7"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_20261127.json",
      "blob": "955081bda0d4a47d8eff6200a010943da7bd0cf2",
      "sha256": "3bc923d20fe3848c0615313dac6ff20b25062b0fa3b8f0010f11c35f7646e188"
    },
    {
      "path": "carr-library/packaging/build_windows_bundle.py",
      "blob": "b08ff89f27de3406aa1a54999fb555f0d3d6206d",
      "sha256": "54abb433e9462a361afbda02d1a630bfee211130cfc9d9c618d71808749de56e"
    },
    {
      "path": "carr-library/packaging/probe_standard_update_windows.py",
      "blob": "3ac3401e48e937c78142e8d296cb408f32df0429",
      "sha256": "103c1eff3fa1e6d18dedf0dd588c3024eaef4e79f320a1cf9d9a16c9995cb44e"
    },
    {
      "path": "carr-library/packaging/source_wheel.py",
      "blob": "bba3d0cda29b475d51347434d832af9187840547",
      "sha256": "fbac5259cba4dc89269d114482f2f0af8ae464ecac84e2505860263f64375d85"
    },
    {
      "path": "carr-library/packaging/spellcheck-sbom.json",
      "blob": "512da9a43eaf2f0c9e7ab58ffdf55cea3b82851c",
      "sha256": "013e3087790ac1e003c09c1e8195becbde5c786de37c92afcf902e845d6d2016"
    },
    {
      "path": "carr-library/packaging/spellcheck.lock",
      "blob": "bfb377fc44e6b10a0645e0ed5c414431fa687d93",
      "sha256": "48298b3334d9c85f80a7ac1432825d8f493cb6f696d658ee9697dd472106e6da"
    },
    {
      "path": "carr-library/packaging/windows-integrated-cp311.lock",
      "blob": "d2ced1652d80b33680a7247ca1afa47fd271d8f4",
      "sha256": "12d587307f4ca4ebfadc881726ee9f0710b2f58af797fdebd5d4a732cc803edd"
    },
    {
      "path": "carr-library/packaging/windows-integrated-sbom.cdx.json",
      "blob": "6b6b40dfa5689d3b9a9f2229a36adee29c0ead5a",
      "sha256": "a8e0dd50c3eeb598c6b33f00057aea9fed4749367b434796be57813eac9e6a79"
    },
    {
      "path": "carr-library/pyproject.toml",
      "blob": "fbd760b50129533fc3a42e9a0ad88d34c662c68c",
      "sha256": "c0c05f0eddb51964c9346b1eaa8457f684c1350ac5a1f5c18f314d6a5058fbc4"
    },
    {
      "path": "carr-library/scripts/assistant_interactive_acceptance_oracle.json",
      "blob": "5dd9328ec9cac5b2d00de3ea38328ddc36b87617",
      "sha256": "4f416bb58d7931a9c2d2d9042a40fea5c35867c8418cc93eed5925f5cb7fe261"
    },
    {
      "path": "carr-library/scripts/ci_check.py",
      "blob": "05c0b40b54085965ed8cae8741138a6631e1d659",
      "sha256": "5347df4870f859e33a5d0d6938d493b4e19d53613926fc302d9992026fc003cc"
    },
    {
      "path": "carr-library/scripts/ci_standard_installer.ps1",
      "blob": "f1c00bcdb02b520316d2d9832f0ce4ce61bd2905",
      "sha256": "4f3a33aee06fd2d471f710ee6ed6db57623a2db6fcd644c2c25a4a643e4304d1"
    },
    {
      "path": "carr-library/scripts/ci_standard_update.ps1",
      "blob": "0c949fa71eb4e3ebc9e542a42f7f4334347f9e5b",
      "sha256": "0fd46978c914302545533b9d6faa708475f4830b77b9112fa15f6d9ab224fa7a"
    },
    {
      "path": "carr-library/scripts/ci_watchdog.py",
      "blob": "10482b73dca31ab90796f4c2c2dcc105c20c9969",
      "sha256": "e02be6a6c3406bdf1d9d4c24673363894d03a1ee7948b3b77d6b20fcc2bfc057"
    },
    {
      "path": "carr-library/scripts/current_source_binding.json",
      "blob": "18d33e57f6a8916f62ac7cbfd93ec4ea045ce612",
      "sha256": "2a9262c87131f8a14d39bb5620b0d9a589480b28d7e2187260d1e3326441c4ae"
    },
    {
      "path": "carr-library/scripts/current_source_binding.py",
      "blob": "88f7f89a900c4f317e85e64fcc3e8ada8255d1cb",
      "sha256": "1ee4eb2f0620625a41cbb92d2e8ab9607dc1c7f8865db1cacda3aafc96806f91"
    },
    {
      "path": "carr-library/scripts/local_translation_acceptance.py",
      "blob": "a8b9da58abd0692b4c2d6cfcb93639fe63a7eee9",
      "sha256": "7c40cb00b44c1c7d9e4bb2abc09ace5eaeebef3f5c355675a0fcb5a8de3b9a96"
    },
    {
      "path": "carr-library/scripts/local_translation_oracles.json",
      "blob": "1a47e740f1e02a76bc0b92751ccf597d67adfbe7",
      "sha256": "7f593b89512bb298c145bbfc92da83e5d58272120907b4adaab586850b6a1ec8"
    },
    {
      "path": "carr-library/scripts/qualify_reader_appearance.py",
      "blob": "ddb136cfe174c4a92b381c14e1d3ce28b93fd0e9",
      "sha256": "e4a50794feea26348efccc0ef59ce1bc5cd818eff005236f005571a4d680c042"
    },
    {
      "path": "carr-library/scripts/qualify_standard_library.py",
      "blob": "47e868ebfd69cab27a395cda436a4eece1c60643",
      "sha256": "2d27dfb2266e8ddccc530066be985e61d267695f48ff32acdae8a87ed9b219a0"
    },
    {
      "path": "carr-library/scripts/r7_native_gate.py",
      "blob": "29e75a6415eb914894e9aec62b87b315ccb97f16",
      "sha256": "45fc302646b0c6c4e6fa0783fabe6fafcecf43477360da137286c81af6353a5e"
    },
    {
      "path": "carr-library/scripts/r7_native_oracles.json",
      "blob": "41ef518188776ad2624b0945f339f50a43bf44a3",
      "sha256": "0810b01b5b6952a59c634f38fce9c00997fadbbcacc6455bd8e00a7a32fee6ba"
    },
    {
      "path": "carr-library/scripts/reader_appearance_acceptance_oracle.json",
      "blob": "a63625ec4911c9258927fff5dd8f32e7efe9f665",
      "sha256": "b9fa9c2723147856c443e46471af52a66541baf549419ec997503017a7bb302f"
    },
    {
      "path": "carr-library/scripts/reader_interactive_native_gate.py",
      "blob": "7e415972d50ae4851934e60e585b739add6242e4",
      "sha256": "4d2a23ea94e0fb5c14c3ddf987eaf258cc77e8f4a6f8d913fa485f115dfdac2b"
    },
    {
      "path": "carr-library/scripts/repack_spellcheck.py",
      "blob": "bef41d77b934540e37ad64624f69279d15a3c802",
      "sha256": "e4ec44a833022e669a5e00500db61fe5b87f2d9b83d04e6b3ce7c1a129fbc59d"
    },
    {
      "path": "carr-library/scripts/standard_qualification_shell_acceptance.py",
      "blob": "ec240ce21e39f261a09bf4403179be894c548e8d",
      "sha256": "102db305ff704b743f696aad77df7b4d23ba8328dc310b710dff9b443b083d54"
    },
    {
      "path": "carr-library/scripts/translation_scope_acceptance.py",
      "blob": "60d841da5b74fde0ee8491899c12aa516b461851",
      "sha256": "a27bcea6d5570cab5764828c861c033e75e8906d397b3daed1794add82aa3f82"
    },
    {
      "path": "carr-library/scripts/translation_scope_oracles.json",
      "blob": "2f2f032e4e3b8d3263e1a7bec1e5fe731bfab9d2",
      "sha256": "d3a99994e83ccf97eb0dd7228fbfd189a8b98b2be29bafda915acb0abb10b046"
    },
    {
      "path": "carr-library/scripts/v3_acceptance_oracles.json",
      "blob": "5e310a4a3ce5636762dc163b58447f22e7214576",
      "sha256": "b4f7c9158e2fbcd6a33bb2490335d5e16fefbedf2e515c4d497b57c437ca6a96"
    },
    {
      "path": "carr-library/src/carr_library/reader/spellcheck_backend.json",
      "blob": "f02de9d16fd8210a644ff383543081f63fb2a2c4",
      "sha256": "6f5020e040603f8f29fc83c99c8d121b9ef80b1f855bc72904317c820809462b"
    },
    {
      "path": "carr-library/tests/loopback/test_local_planning.py",
      "blob": "052f67e286ad8fd6eef5ca3274575dd6c177e9ab",
      "sha256": "b4bacd663fc19e945db6b6f1fddff758b1993f7310e673357755ab84482dace7"
    }
  ],
  "census_paths": [
    "carr-library/docs/evidence/canonical-final-selected-census-20261128.json",
    "carr-library/docs/evidence/canonical-complete-module-functions-20261128.json",
    "carr-library/docs/evidence/canonical-complete-qualified-functions-20261128.json",
    "carr-library/docs/evidence/canonical-complete-collection-reconciliation-20261128.json"
  ],
  "expected_windows_functions": {
    "test_owned_launch_assigns_before_resume_without_changing_native_globals": 1,
    "test_launch_failure_closes_only_exact_owned_handles": 4,
    "test_concurrent_launcher_keeps_unrelated_process_outside_owned_proxy": 1,
    "test_job_uses_kill_on_close_without_breakaway_and_closes_on_configuration_failure": 2,
    "test_windows_stop_closes_owned_job_even_after_helper_exit": 2,
    "test_stream_thread_start_failure_stops_actual_worker": 2,
    "test_windows_cancellation_stops_descendant_after_its_helper_exits": 2,
    "test_native_concurrent_unrelated_process_survives_owned_cancellation": 1,
    "test_owned_member_settlement_waits_for_original_handles_after_accounting_zero": 1,
    "test_owned_member_settlement_rechecks_children_admitted_during_parent_stop": 1,
    "test_owned_member_settlement_never_terminates_a_foreign_reused_pid": 1,
    "test_owned_member_inventory_enforces_complete_bounded_identity_reads": 6,
    "test_owned_member_failure_retains_original_identity_for_same_owner_retry": 4,
    "test_owned_member_open_refusal_requires_fresh_exact_job_disappearance": 3,
    "test_owned_member_access_denied_termination_does_not_replace_handle_wait": 1,
    "test_owned_member_retained_handle_cap_refuses_without_dropping_owners": 1,
    "test_owned_member_concurrent_cleanup_refuses_without_touching_retained_state": 1,
    "test_constructor_abort_retains_job_handles_and_scopes_until_same_owner_retry": 4,
    "test_constructor_abort_retains_creation_owned_suspended_leader_after_assignment_refusal": 1,
    "test_constructor_abort_before_process_creation_retains_only_the_uncertain_job_close": 1,
    "test_constructor_abort_defers_original_interrupt_until_same_family_settles": 2,
    "test_constructor_cleanup_import_refuses_before_any_native_owner": 1,
    "test_constructor_abort_refuses_unwitnessed_preclosed_handle_before_native_use": 1,
    "test_native_constructor_failure_retains_descendant_and_scopes_until_confirmed_abort": 1,
    "test_ci_private_launcher_uses_selected_cleanup_after_constructor_refusal": 1
  },
  "collections": [
    {
      "source_commit": "5a01ebb8933eb0b6795832d50071c2a603b9c155",
      "plan_sha256": "5a190c4e2273ffc4034661f6057da144aa16b7c549fa41630aa9ca0d1e67df49",
      "selectors": [
        "tests/assistant/test_topic_tools.py",
        "tests/assistant/test_translation_structure.py",
        "tests/assistant/test_typed_local_tools.py",
        "tests/assistant/test_workflow_templates.py",
        "tests/audio/test_audio_signal_measurements.py",
        "tests/audio/test_capture_ownership.py",
        "tests/audio/test_managed_playback_queue.py",
        "tests/audio/test_media_conversion.py",
        "tests/audio/test_native_process_compatibility.py",
        "tests/audio/test_native_sapi.py",
        "tests/audio/test_owned_audio_processes.py",
        "tests/audio/test_playback.py",
        "tests/audio/test_recording.py",
        "tests/audio/test_recording_controls.py",
        "tests/audio/test_windows_process.py",
        "tests/conversion/test_calibre_process_ownership.py",
        "tests/e2e/test_large_pdf_original.py",
        "tests/e2e/test_search_pages_cli.py",
        "tests/e2e/test_source_file.py",
        "tests/e2e/test_streamed_source_import.py",
        "tests/ingest/test_scan_pagination.py",
        "tests/ingest/test_source_profile_compatibility.py",
        "tests/operations/test_resources.py",
        "tests/packaging/test_ci_check.py",
        "tests/packaging/test_library_corpus_benchmark.py",
        "tests/packaging/test_native_launcher.py",
        "tests/search/test_search_pagination.py",
        "tests/search/test_source_pagination.py",
        "tests/spelling/test_component.py",
        "tests/spelling/test_spellcheck.py",
        "tests/storage/test_canonical_common_backup.py",
        "tests/storage/test_recording_backup.py",
        "tests/storage/test_scan_pages_backup.py",
        "tests/test_transcription_job_binding.py",
        "tests/transcription/test_supplied_worker_bridge.py",
        "tests/ui/test_live_playback_controls.py",
        "tests/ui/test_media_conversion.py"
      ],
      "test_blobs": {
        "tests/assistant/test_topic_tools.py": "c56bc8fa6249f4bfe5105ba71815ad6c3a6cea4d",
        "tests/assistant/test_translation_structure.py": "c66bcef412206b794c0029f984414bfbf769eda5",
        "tests/assistant/test_typed_local_tools.py": "d399a6b008104ae4863e5db1b2f587289f2b5605",
        "tests/assistant/test_workflow_templates.py": "6ce5593df25f067b7fb841b95f9459f3a17ce0a5",
        "tests/audio/test_audio_signal_measurements.py": "d84ae32dadcb95844903ef0d1ea87bbc9cb636ff",
        "tests/audio/test_capture_ownership.py": "360454782986f95eee5b9ae4c3f17b2d74a7ade3",
        "tests/audio/test_managed_playback_queue.py": "5a69b962f75d1335dd9caebdf76ea16dc1b4cf4e",
        "tests/audio/test_media_conversion.py": "70351c43e5fd0b1ce003898e7d93d9f6ca4a4308",
        "tests/audio/test_native_process_compatibility.py": "743cc0c84b4df321f14c462e465694c52cae1826",
        "tests/audio/test_native_sapi.py": "bf396d164e9fbb1b65f791e5fd20efb662dea572",
        "tests/audio/test_owned_audio_processes.py": "e12b19b542a61d06f992cc48c7e5bdd98d80214b",
        "tests/audio/test_playback.py": "74af31749289f3fe5004998267da6384d86e1673",
        "tests/audio/test_recording.py": "65eea76589b5c8c024a3d6bebf61ad66620e11aa",
        "tests/audio/test_recording_controls.py": "a020132d468c881ac0e4d07e3dea0061d5a8b6e6",
        "tests/audio/test_windows_process.py": "837a8c37d0bc368f6d4fee3684f30e07c454e086",
        "tests/conversion/test_calibre_process_ownership.py": "fb2749990a814a9b2d564d91b71d689bf6303ec4",
        "tests/e2e/test_large_pdf_original.py": "24d33d8b0388b4cd76bbd6a2698552f36957bad2",
        "tests/e2e/test_search_pages_cli.py": "c8ed1d9f53c444b337f60fe359a789236d326111",
        "tests/e2e/test_source_file.py": "e91a31401010249ca699a30edea3168486cf9709",
        "tests/e2e/test_streamed_source_import.py": "d9237e81eec9bd464acdca3c06d5ab2a6552a7c3",
        "tests/ingest/test_scan_pagination.py": "56739009c1f3adb6b2e79777c17991d65b4bf2dd",
        "tests/ingest/test_source_profile_compatibility.py": "1f1eead6f607b2fa3b49c981e6138446cbd6c777",
        "tests/operations/test_resources.py": "8956677432138c4896da84fcf6dba479f7436524",
        "tests/packaging/test_ci_check.py": "bb6a8c31b28d6a870441a26463038b3b30f67bb0",
        "tests/packaging/test_library_corpus_benchmark.py": "80b2261523153ee2add868c53eb8848953d7c65a",
        "tests/packaging/test_native_launcher.py": "52bfbb5c5f45ef82a8bdd8adf4a0ffd2612a7f68",
        "tests/search/test_search_pagination.py": "cad332e434597eee7523f7281057351312b315d1",
        "tests/search/test_source_pagination.py": "00d99d9d2c2171032ce92b7fdf52dc1afe5933a0",
        "tests/spelling/test_component.py": "04ca210563536ba976a3e8fc85dafa1b6a0a3c60",
        "tests/spelling/test_spellcheck.py": "8ed09f73c4a915d830fb553694e891f27b62696a",
        "tests/storage/test_canonical_common_backup.py": "e2420920571f711c14808ee365ff99e0e52679b0",
        "tests/storage/test_recording_backup.py": "5945e30d865d9ebc7148631afd6d3fbe72f044e1",
        "tests/storage/test_scan_pages_backup.py": "e00deb82f8b74801278e2d724ee2f00ff71401c6",
        "tests/test_transcription_job_binding.py": "ef0f6acfda0de4ef151dc6eb64ba6e1e82f9f277",
        "tests/transcription/test_supplied_worker_bridge.py": "c2536d290c531bbddaad9766d445f1869f97fbfa",
        "tests/ui/test_live_playback_controls.py": "69723ae8c3e2e763b032239a8e5c21a8ad1c215e",
        "tests/ui/test_media_conversion.py": "c30107146e57992d2d8682c4b68ba2010e5e4469"
      }
    },
    {
      "source_commit": "3e7a0c50d117accadd380587a49e0c5a16251a0c",
      "plan_sha256": "22e0d248b9b1e5e7f9c05efd0b4314d41f9675fbacd08fcb4272a448b04180b5",
      "selectors": [
        "tests/operations/test_resources.py"
      ],
      "test_blobs": {
        "tests/operations/test_resources.py": "8a89170f3410f16d9cf8d355cfc3846d70c86793"
      }
    }
  ],
  "changed_selected_test_blobs": {
    "tests/assistant/test_topic_tools.py": "c56bc8fa6249f4bfe5105ba71815ad6c3a6cea4d",
    "tests/assistant/test_translation_structure.py": "c66bcef412206b794c0029f984414bfbf769eda5",
    "tests/assistant/test_typed_local_tools.py": "d399a6b008104ae4863e5db1b2f587289f2b5605",
    "tests/assistant/test_workflow_templates.py": "6ce5593df25f067b7fb841b95f9459f3a17ce0a5",
    "tests/audio/test_audio_signal_measurements.py": "d84ae32dadcb95844903ef0d1ea87bbc9cb636ff",
    "tests/audio/test_capture_ownership.py": "360454782986f95eee5b9ae4c3f17b2d74a7ade3",
    "tests/audio/test_managed_playback_queue.py": "5a69b962f75d1335dd9caebdf76ea16dc1b4cf4e",
    "tests/audio/test_media_conversion.py": "70351c43e5fd0b1ce003898e7d93d9f6ca4a4308",
    "tests/audio/test_native_process_compatibility.py": "743cc0c84b4df321f14c462e465694c52cae1826",
    "tests/audio/test_native_sapi.py": "bf396d164e9fbb1b65f791e5fd20efb662dea572",
    "tests/audio/test_owned_audio_processes.py": "e12b19b542a61d06f992cc48c7e5bdd98d80214b",
    "tests/audio/test_playback.py": "74af31749289f3fe5004998267da6384d86e1673",
    "tests/audio/test_recording.py": "65eea76589b5c8c024a3d6bebf61ad66620e11aa",
    "tests/audio/test_recording_controls.py": "a020132d468c881ac0e4d07e3dea0061d5a8b6e6",
    "tests/audio/test_windows_process.py": "837a8c37d0bc368f6d4fee3684f30e07c454e086",
    "tests/conversion/test_calibre_process_ownership.py": "fb2749990a814a9b2d564d91b71d689bf6303ec4",
    "tests/e2e/test_large_pdf_original.py": "24d33d8b0388b4cd76bbd6a2698552f36957bad2",
    "tests/e2e/test_search_pages_cli.py": "c8ed1d9f53c444b337f60fe359a789236d326111",
    "tests/e2e/test_source_file.py": "e91a31401010249ca699a30edea3168486cf9709",
    "tests/e2e/test_streamed_source_import.py": "d9237e81eec9bd464acdca3c06d5ab2a6552a7c3",
    "tests/ingest/test_scan_pagination.py": "56739009c1f3adb6b2e79777c17991d65b4bf2dd",
    "tests/ingest/test_source_profile_compatibility.py": "1f1eead6f607b2fa3b49c981e6138446cbd6c777",
    "tests/operations/test_resources.py": "8a89170f3410f16d9cf8d355cfc3846d70c86793",
    "tests/packaging/test_ci_check.py": "bb6a8c31b28d6a870441a26463038b3b30f67bb0",
    "tests/packaging/test_native_launcher.py": "52bfbb5c5f45ef82a8bdd8adf4a0ffd2612a7f68",
    "tests/search/test_search_pagination.py": "cad332e434597eee7523f7281057351312b315d1",
    "tests/search/test_source_pagination.py": "00d99d9d2c2171032ce92b7fdf52dc1afe5933a0",
    "tests/spelling/test_component.py": "04ca210563536ba976a3e8fc85dafa1b6a0a3c60",
    "tests/spelling/test_spellcheck.py": "8ed09f73c4a915d830fb553694e891f27b62696a",
    "tests/storage/test_canonical_common_backup.py": "e2420920571f711c14808ee365ff99e0e52679b0",
    "tests/storage/test_recording_backup.py": "5945e30d865d9ebc7148631afd6d3fbe72f044e1",
    "tests/storage/test_scan_pages_backup.py": "e00deb82f8b74801278e2d724ee2f00ff71401c6",
    "tests/test_transcription_job_binding.py": "ef0f6acfda0de4ef151dc6eb64ba6e1e82f9f277",
    "tests/ui/test_live_playback_controls.py": "69723ae8c3e2e763b032239a8e5c21a8ad1c215e",
    "tests/ui/test_media_conversion.py": "c30107146e57992d2d8682c4b68ba2010e5e4469"
  }
};
function sha256Utf8(value){
 const text=unescape(encodeURIComponent(value)), n=text.length, padded=Math.ceil((n+9)/64)*64;
 const b=new Uint8Array(padded); for(let i=0;i<n;i++)b[i]=text.charCodeAt(i); b[n]=128;
 const high=Math.floor(n/0x20000000),low=(n*8)>>>0;
 for(let i=0;i<4;i++){b[padded-8+i]=(high>>>(24-8*i))&255;b[padded-4+i]=(low>>>(24-8*i))&255;}
 const h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
 const k=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
 const ro=(x,n)=>(x>>>n)|(x<<(32-n)),w=new Uint32Array(64);
 for(let off=0;off<padded;off+=64){
 for(let i=0;i<16;i++){const p=off+i*4;w[i]=(b[p]<<24)|(b[p+1]<<16)|(b[p+2]<<8)|b[p+3];}
 for(let i=16;i<64;i++){const s0=ro(w[i-15],7)^ro(w[i-15],18)^(w[i-15]>>>3),s1=ro(w[i-2],17)^ro(w[i-2],19)^(w[i-2]>>>10);w[i]=(w[i-16]+s0+w[i-7]+s1)>>>0;}
 let[a,c,d,e,f,g,j,l]=h;
 for(let i=0;i<64;i++){const t1=(l+(ro(f,6)^ro(f,11)^ro(f,25))+((f&g)^((~f)&j))+k[i]+w[i])>>>0,t2=((ro(a,2)^ro(a,13)^ro(a,22))+((a&c)^(a&d)^(c&d)))>>>0;l=j;j=g;g=f;f=(e+t1)>>>0;e=d;d=c;c=a;a=(t1+t2)>>>0;}
 [a,c,d,e,f,g,j,l].forEach((v,i)=>h[i]=(h[i]+v)>>>0);
 }
 return h.map(x=>x.toString(16).padStart(8,"0")).join("");
}
function sha1Binary(raw){
 const n=raw.length,size=Math.ceil((n+9)/64)*64,b=new Uint8Array(size);
 for(let i=0;i<n;i++)b[i]=raw.charCodeAt(i);b[n]=128;
 const hi=Math.floor(n/0x20000000),lo=(n*8)>>>0;
 for(let i=0;i<4;i++){b[size-8+i]=(hi>>>(24-8*i))&255;b[size-4+i]=(lo>>>(24-8*i))&255;}
 let h=[0x67452301,0xefcdab89,0x98badcfe,0x10325476,0xc3d2e1f0];
 const rotate=(x,n)=>((x<<n)|(x>>>(32-n)))>>>0,w=new Uint32Array(80);
 for(let offset=0;offset<size;offset+=64){
  for(let i=0;i<16;i++){const j=offset+4*i;w[i]=((b[j]<<24)|(b[j+1]<<16)|(b[j+2]<<8)|b[j+3])>>>0;}
  for(let i=16;i<80;i++)w[i]=rotate(w[i-3]^w[i-8]^w[i-14]^w[i-16],1);
  let [a,c2,c,d,e]=h;
  for(let i=0;i<80;i++){const f=i<20?((c2&c)|(~c2&d)):i<40?(c2^c^d):i<60?((c2&c)|(c2&d)|(c&d)):(c2^c^d);const k=i<20?0x5a827999:i<40?0x6ed9eba1:i<60?0x8f1bbcdc:0xca62c1d6;const t=(rotate(a,5)+f+e+k+w[i])>>>0;e=d;d=c;c=rotate(c2,30);c2=a;a=t;}
  h=[(h[0]+a)>>>0,(h[1]+c2)>>>0,(h[2]+c)>>>0,(h[3]+d)>>>0,(h[4]+e)>>>0];
 }
 return h.map(x=>x.toString(16).padStart(8,"0")).join("");
}
function gitBlob(raw){const b=unescape(encodeURIComponent(raw));return sha1Binary("blob "+b.length+"\0"+b);}
function assignment(source,name){
 const marker=name+" = ";
 const expression=new RegExp("^"+name+"\\s*=","gm");
 const found=[...source.matchAll(expression)];
 if(found.length!==1)throw Error("Ambiguous original definition: "+name);
 const start=found[0].index+marker.length;
 if(source.slice(found[0].index,start)!==marker)throw Error("Unexpected assignment spacing: "+name);
 let end=start,depth=0,quoted=false,escaped=false;
 for(;end<source.length;end++){
  const c=source[end];
  if(quoted){if(escaped)escaped=false;else if(c==="\\")escaped=true;else if(c==='"')quoted=false;continue;}
  if(c==='"'){quoted=true;continue;}
  if(c==="["||c==="{")depth++;
  if(c==="]"||c==="}")depth--;
  if(c==="\n"&&depth===0)break;
  if(depth<0)throw Error("Unbalanced literal: "+name);
 }
 if(quoted||depth||end===source.length)throw Error("Incomplete literal: "+name);
 const raw=source.slice(start,end),value=JSON.parse(raw);
 return {name,start,end,raw,value};
}
function masked(source,names){
 const ranges=names.map(name=>assignment(source,name)).sort((a,b)=>b.start-a.start);
 let result=source;for(const r of ranges)result=result.slice(0,r.start)+"__REVIEWED_"+r.name+"__"+result.slice(r.end);
 return result;
}
function ensure(value,message){if(!value)throw new Error(message);}
function stable(value){if(Array.isArray(value))return value.map(stable);if(value&&typeof value==="object")return Object.fromEntries(Object.keys(value).sort().map(k=>[k,stable(value[k])]));return value;}
function canonical(value){return JSON.stringify(stable(value));}
function sameData(a,b,message){ensure(canonical(a)===canonical(b),message);}
function clone(value){return JSON.parse(JSON.stringify(value));}
function utf8Bytes(value){return unescape(encodeURIComponent(value)).length;}
function keysEqual(value,keys,message){ensure(value&&typeof value==="object"&&!Array.isArray(value),message);sameData(Object.keys(value).sort(),[...keys].sort(),message);}
function canonicalJson(raw){const value=JSON.parse(raw);ensure(JSON.stringify(value,null,2)+"\n"===raw,"Census JSON differs from the reviewed producer's exact two-space JSON+LF encoding.");return value;}
function verifyBody(raw,blob,checksum){
 ensure(typeof raw==="string"&&utf8Bytes(raw)>0&&utf8Bytes(raw)<=POLICY.metadata_max_bytes,"Missing or oversized bounded source/metadata body.");
 ensure(/^[a-f0-9]{40}$/.test(blob),"Missing Git blob.");ensure(gitBlob(raw)===blob,"Git identity differs from actual bytes.");
 if(checksum!==undefined)ensure(sha256Utf8(raw)===checksum,"Source body SHA256 differs.");
 return {blob,sha256:sha256Utf8(raw)};
}
function populationCases(population){
 ensure(population&&typeof population==="object"&&!Array.isArray(population)&&Object.keys(population).length>0,"Missing test population.");
 let total=0;
 for(const [owner,functions]of Object.entries(population)){
  ensure(owner.split(".").every(x=>/^[A-Za-z_][A-Za-z0-9_]*$/.test(x)),"Malformed qualified owner.");
  ensure(functions&&typeof functions==="object"&&!Array.isArray(functions)&&Object.keys(functions).length>0,"Missing functions.");
  for(const [name,count]of Object.entries(functions)){ensure(/^[A-Za-z_][A-Za-z0-9_]*$/.test(name)&&Number.isSafeInteger(count)&&count>0&&count<=100000,"Malformed function identity/count.");total+=count;}
 }
 ensure(total>0&&total<=200000,"Unbounded population.");return total;
}
function moduleFor(owner,modules){const candidates=modules.filter(m=>owner===m||owner.startsWith(m+".")).sort((a,b)=>b.length-a.length);ensure(candidates.length>0&&(candidates.length===1||candidates[0].length>candidates[1].length),"Unknown or ambiguous class owner.");return candidates[0];}
function normalizeQualified(qualified,modules){
 populationCases(qualified);const result={};
 for(const [owner,functions]of Object.entries(qualified)){const module=moduleFor(owner,modules);result[module]??={};for(const [name,count]of Object.entries(functions))result[module][name]=(result[module][name]||0)+count;}
 return result;
}
function selectedQualified(full,qualified,selectors,mode){
 ensure(mode==="source"||mode==="installed","Unknown population mode.");
 const modules=Object.keys(full),entries=Object.entries(qualified).map(([owner,functions])=>({owner,functions,module:moduleFor(owner,modules)})),result={},seen=new Set();let weighted=0;
 for(const selector of selectors){
  ensure(typeof selector==="string"&&selector.length<4096,"Malformed selector.");
  const [path,...nodes]=selector.split("::"),file=path.endsWith(".py"),prefix=(file?path.slice(0,-3):path).replaceAll("/",".");
  ensure(file||mode==="source","Installed directory selector.");let admitted=0;
  for(const {owner,functions,module}of entries){
   if(file?module!==prefix:!module.startsWith(prefix+"."))continue;
   for(const [name,count]of Object.entries(functions)){
    const tail=[...owner.slice(module.length).split(".").filter(Boolean),name];if(nodes.length&&canonical(nodes)!==canonical(tail))continue;
    const key=owner+"::"+name;ensure(mode!=="installed"||!seen.has(key),"Installed selector duplicates a qualified identity.");
    seen.add(key);result[owner]??={};if(result[owner][name]!==undefined)ensure(result[owner][name]===count,"Repeated source identity changed multiplicity.");
    result[owner][name]=count;weighted+=count;admitted+=count;
   }
  }
  ensure(admitted>0,"Selector admits no observed cases: "+selector);
 }
 return {qualified:result,functions:normalizeQualified(result,modules),weighted};
}
function replaceValues(source,values){
 const spans=POLICY.constant_names.map(name=>assignment(source,name)).sort((a,b)=>b.start-a.start);
 let result=source;for(const r of spans){ensure(Object.prototype.hasOwnProperty.call(values,r.name),"Missing replacement");result=result.slice(0,r.start)+JSON.stringify(values[r.name],null,4)+result.slice(r.end);}return result;
}
function inspectBaseline(base){
 keysEqual(base,POLICY.baseline_files.map(x=>x.path),"Baseline file inventory changed.");
 for(const row of POLICY.baseline_files)verifyBody(base[row.path],row.blob,row.sha256);
 const source=base[POLICY.reader_path];
 ensure(sha256Utf8(masked(source,POLICY.constant_names))===POLICY.masked_reader_sha256,"Baseline outside-four-range identity changed.");
 const values=Object.fromEntries(POLICY.constant_names.map(name=>[name,assignment(source,name).value]));
 ensure(replaceValues(source,values)===source,"Original constants do not round-trip byte-exactly.");
 return {source,values};
}
function checkHistoricalProjection(base){
 inspectBaseline(base);
 const [selected,full,qualified]=POLICY.census_paths.map(p=>canonicalJson(base[p]));
 const oracle=canonicalJson(base[POLICY.v3_path]),source=selectedQualified(full.functions,qualified.qualified_functions,selected.source_selectors,"source"),installed=selectedQualified(full.functions,qualified.qualified_functions,selected.installed_selectors,"installed");
 sameData(source.qualified,selected.qualified_functions.source,"Historical source qualified projection differs.");
 sameData(installed.qualified,selected.qualified_functions.installed,"Historical installed qualified projection differs.");
 sameData(source.functions,oracle.source,"Historical source module projection differs.");
 sameData(installed.functions,oracle.installed,"Historical installed module projection differs.");
 ensure(source.weighted===selected.source_executed_cases,"Historical source multiplicity differs.");
 return {status:"HISTORICAL_DATA_JS_CONSISTENCY_ONLY",source_unique:populationCases(source.functions),source_weighted:source.weighted,installed:populationCases(installed.functions),source_selectors:selected.source_selectors.length,installed_selectors:selected.installed_selectors.length,current_census_created:false,reader_or_application_executed:false};
}
function rebindReader(base,actual){
 // This transforms independently authenticated, completed collection inputs.
 // It performs no I/O, imports, archive execution, target binding or census creation.
 keysEqual(actual,["schema","reviewed_source","tree_blobs","files","collections"],"Actual rebind inputs are missing or have unknown fields.");
 ensure(actual.schema==="carr.main-reader-observed-rebind-input/1","Unexpected observed input schema.");
 keysEqual(actual.reviewed_source,["commit","tree"],"Reviewed source identity fields differ.");
 for(const v of Object.values(actual.reviewed_source))ensure(typeof v==="string"&&/^[a-f0-9]{40}$/.test(v),"Reviewed source must be an actual Git identity.");
 const original=inspectBaseline(base),baseConfig=JSON.parse(base[POLICY.canonical_config_path]),baseOverlay=JSON.parse(base[POLICY.overlay_path]),baseDesign=JSON.parse(base[POLICY.design_path]);
 const baseDocs=POLICY.census_paths.map(p=>canonicalJson(base[p])),baseOracle=canonicalJson(base[POLICY.v3_path]);
 keysEqual(actual.files,[...POLICY.current_bindings.map(r=>r.path),...POLICY.census_paths],"Source/census input file set differs.");
 ensure(actual.tree_blobs&&typeof actual.tree_blobs==="object"&&!Array.isArray(actual.tree_blobs),"Missing reviewed Git file map.");
 const bindings=POLICY.current_bindings.map(prior=>{
  const raw=actual.files[prior.path],blob=actual.tree_blobs[prior.path],hashes=verifyBody(raw,blob);
  if(prior.path!==POLICY.v3_path)sameData(hashes,{blob:prior.blob,sha256:prior.sha256},"An additional source pin changed without review: "+prior.path);
  return {path:prior.path,...hashes};
 });
 ensure(bindings.length===32&&new Set(bindings.map(r=>r.path)).size===32,"The 32-path inventory changed.");
 const documentPins=POLICY.census_paths.map(path=>({path,...verifyBody(actual.files[path],actual.tree_blobs[path])}));
 const docs=POLICY.census_paths.map(p=>canonicalJson(actual.files[p])),[selected,fullDocument,qualifiedDocument,reconciliation]=docs;
 const [oldSelected,oldFullDocument,oldQualifiedDocument,oldReconciliation]=baseDocs;
 const oracle=canonicalJson(actual.files[POLICY.v3_path]),full=fullDocument.functions,qualified=qualifiedDocument.qualified_functions;
 for(let i=0;i<docs.length;i++){sameData(docs[i].schema,baseDocs[i].schema,"Census schema changed.");sameData(docs[i].status,baseDocs[i].status,"Census status changed.");ensure(docs[i].runtime_acceptance==="NOT_RUN","Collection became a runtime claim.");}
 ensure(docs.every(d=>d.subject_source===selected.subject_source)&&/^[a-f0-9]{40}$/.test(selected.subject_source),"Census documents have inconsistent source subjects.");
 ensure(reconciliation.application_and_test_source===POLICY.reviewed_application.commit,"Census does not bind the reviewed application/test source.");
 const expectedFull=clone(oldFullDocument.functions),expectedQualified=clone(oldQualifiedDocument.qualified_functions);
 expectedFull["tests.audio.test_windows_process"]=clone(POLICY.expected_windows_functions);
 expectedQualified["tests.audio.test_windows_process"]=clone(POLICY.expected_windows_functions);
 sameData(full,expectedFull,"Unreviewed complete module Counter change.");
 sameData(qualified,expectedQualified,"Unreviewed complete qualified Counter change.");
 sameData(normalizeQualified(qualified,Object.keys(full)),full,"Full qualified/module Counters disagree.");
 const fullCases=populationCases(full);
 sameData(reconciliation.all_collected_modules,Object.keys(full).length,"Full module count differs.");
 sameData(reconciliation.all_collected_cases,fullCases,"Full case count differs.");
 sameData(reconciliation.all_collected_qualified_owners,Object.keys(qualified).length,"Full qualified owner count differs.");
 sameData(Object.keys(reconciliation.current_test_blobs).sort(),Object.keys(oldReconciliation.current_test_blobs).sort(),"Tracked test file set changed.");
 ensure(Object.keys(reconciliation.current_test_blobs).length===662,"Tracked test inventory is incomplete.");
 for(const [path,blob]of Object.entries(reconciliation.current_test_blobs))ensure(actual.tree_blobs["carr-library/"+path]===blob,"Tracked test blob differs: "+path);
 const expectedSelectedBlobs=clone(oldSelected.test_blobs);for(const [path,blob]of Object.entries(POLICY.changed_selected_test_blobs)){ensure(path in expectedSelectedBlobs,"Unexpected changed test path.");expectedSelectedBlobs[path]=blob;}
 sameData(selected.test_blobs,expectedSelectedBlobs,"Selected current test binding differs.");
 for(const [path,blob]of Object.entries(selected.test_blobs))ensure(actual.tree_blobs["carr-library/"+path]===blob,"Selected test bytes differ: "+path);
 for(const [path,blob]of Object.entries(oldSelected.test_blobs))if(!(path in reconciliation.current_test_blobs)){
  ensure(blob===selected.test_blobs[path]&&blob===actual.tree_blobs["carr-library/"+path],"Outside-plan selected probe changed or disappeared: "+path);
 }
 sameData(selected.source_selectors,oldSelected.source_selectors,"Main source selector sequence changed.");
 sameData(selected.installed_selectors,oldSelected.installed_selectors,"Main installed selector sequence changed.");
 const sourceProjection=selectedQualified(full,qualified,selected.source_selectors,"source"),installedProjection=selectedQualified(full,qualified,selected.installed_selectors,"installed");
 const projections={source:sourceProjection,installed:installedProjection};
 for(const [mode,projection]of Object.entries(projections)){
  sameData(selected.qualified_functions[mode],projection.qualified,"Selected qualified identities differ: "+mode);
  sameData(oracle[mode],projection.functions,"Pinned oracle differs from selected observed population: "+mode);
 }
 const oracleNonPopulation=clone(oracle),oldOracleNonPopulation=clone(baseOracle);delete oracleNonPopulation.source;delete oracleNonPopulation.installed;delete oldOracleNonPopulation.source;delete oldOracleNonPopulation.installed;
 sameData(oracleNonPopulation,oldOracleNonPopulation,"Nonpopulation V3 contract changed.");
 const counts={source_modules:Object.keys(oracle.source).length,source_cases:populationCases(oracle.source),source_selectors:selected.source_selectors.length,installed_modules:Object.keys(oracle.installed).length,installed_cases:populationCases(oracle.installed),installed_selectors:selected.installed_selectors.length};
 sameData(selected.counts,counts,"Selected population totals differ.");
 sameData(reconciliation.counts,counts,"Reconciliation totals differ.");
 ensure(selected.source_executed_cases===sourceProjection.weighted&&reconciliation.source_executed_cases===sourceProjection.weighted,"Weighted source execution total differs.");
 const selectedPaths=[...new Set([...Object.keys(oracle.source),...Object.keys(oracle.installed)].map(m=>m.replaceAll(".","/")+".py"))].sort();
 sameData(Object.keys(selected.test_blobs).sort(),selectedPaths,"Selected file union differs.");
 const censusDigest=sha256Utf8(canonical({qualified_functions:selected.qualified_functions,test_blobs:selected.test_blobs}));
 ensure(selected.census_sha256===censusDigest,"Selected census digest differs from actual data.");
 sameData(selected.collection_receipts,reconciliation.collection_receipts,"Execution receipt lists differ.");
 ensure(selected.collection_receipts.length===6,"Expected exactly four historical and two new execution receipts.");
 sameData(selected.collection_receipts.slice(0,4),oldSelected.collection_receipts,"Historical execution receipts were rewritten.");
 sameData(reconciliation.corrected_identity_rows,oldReconciliation.corrected_identity_rows,"Historical identity corrections changed.");
 sameData(reconciliation.retained_old_v3,oldReconciliation.retained_old_v3,"Historical protected-population disposition changed.");
 ensure(Array.isArray(actual.collections)&&actual.collections.length===2,"Both completed collection payloads are required.");
 const expectedOrigins=clone(oldReconciliation.module_origins),collectionStats=[];
 for(let index=0;index<2;index++){
  const item=actual.collections[index],policy=POLICY.collections[index],receipt=selected.collection_receipts[4+index];
  keysEqual(item,["receipt","rows","summary"],"Unexpected completed collection fields.");
  sameData(item.receipt,receipt,"Completed collection metadata differs from census receipt.");
  ensure(receipt.source_commit===policy.source_commit&&Number.isSafeInteger(receipt.run_id)&&receipt.run_id>0&&Number.isSafeInteger(receipt.job_id)&&receipt.job_id>0,"Collection execution identity differs.");
  ensure(["success","failure"].includes(receipt.conclusion),"Collection job is not completed.");
  for(const field of ["log","payload"]){ensure(receipt[field]&&Number.isSafeInteger(receipt[field].bytes)&&receipt[field].bytes>0&&/^[a-f0-9]{64}$/.test(receipt[field].sha256),"Missing actual log/payload identity.");}
  ensure(receipt.payload.schema==="carr.integration-collection-payload/1"&&receipt.payload.runtime_acceptance==="NOT_RUN","Collection payload claims runtime acceptance.");
  ensure(receipt.artifact&&Number.isSafeInteger(receipt.artifact.id)&&receipt.artifact.id>0&&Number.isSafeInteger(receipt.artifact.size_in_bytes)&&receipt.artifact.size_in_bytes>0&&/^sha256:[a-f0-9]{64}$/.test(receipt.artifact.digest),"Missing actual artifact metadata.");
  ensure(receipt.artifact.workflow_run.id===receipt.run_id&&receipt.artifact.workflow_run.head_sha===policy.source_commit,"Artifact source/run differs.");
  ensure(Array.isArray(item.rows),"Missing actual collection rows.");
  sameData(item.rows.map(r=>r.selector),policy.selectors,"Completed collection row sequence differs.");
  const summary=item.summary;ensure(summary.schema==="carr.integration-collection-summary/1"&&summary.status==="COLLECTED_NOT_EXECUTED"&&summary.test_bodies_executed===false&&summary.runtime_acceptance==="NOT_RUN","Collection summary is not inert successful collection.");
  ensure(summary.source_commit===policy.source_commit&&summary.run_id===receipt.run_id&&Number.isSafeInteger(summary.run_attempt)&&summary.run_attempt>0&&summary.plan_sha256===policy.plan_sha256,"Collection summary provenance differs.");
  ensure(summary.required_selectors===policy.selectors.length&&summary.all_selectors===policy.selectors.length&&summary.test_files===662,"Collection summary inventory differs.");sameData(summary.required_failed,[],"Required collection failures remain.");
  let cases=0,functions=0;const owners=new Set();
  for(const row of item.rows){
   keysEqual(row,["schema","status","selector","required","process_exit","collection_exit","collection_failures","case_count","functions","qualified_functions","test_bodies_executed"],"Collection row fields differ.");
   ensure(row.schema==="carr.integration-collection/1"&&row.status==="COLLECTED_NOT_EXECUTED"&&row.required===true&&row.test_bodies_executed===false&&row.process_exit===0&&row.collection_exit===0,"Collection row did not succeed inertly.");sameData(row.collection_failures,[],"Collection row has failures.");
   const module=row.selector.slice(0,-3).replaceAll("/",".");
   sameData(row.functions,{[module]:full[module]},"Observed module functions differ from saved full census.");
   const expectedRowQualified=Object.fromEntries(Object.entries(qualified).filter(([owner])=>owner===module||owner.startsWith(module+".")));
   sameData(row.qualified_functions,expectedRowQualified,"Observed qualified functions differ from saved census.");
   const n=populationCases(row.functions);ensure(row.case_count===n,"Row case total differs.");cases+=n;functions+=Object.keys(full[module]).length;for(const owner of Object.keys(row.qualified_functions))owners.add(owner);
   expectedOrigins[module]={cases:n,git_blob:policy.test_blobs[row.selector],job_id:receipt.job_id,path:"carr-library/"+row.selector,run_id:receipt.run_id,source:policy.source_commit};
  }
  ensure(summary.required_collected_cases===cases,"Collection aggregate case total differs.");
  collectionStats.push({source_commit:policy.source_commit,run_id:receipt.run_id,job_id:receipt.job_id,run_attempt:summary.run_attempt,selectors:item.rows.length,cases,function_keys:functions,qualified_owners:owners.size});
 }
 sameData(reconciliation.module_origins,expectedOrigins,"Sequential module origin replacement differs.");
 const values={CANONICAL_REVIEWED_BINDINGS:bindings,CANONICAL_POPULATIONS:counts,CANONICAL_CENSUS_SHA256:censusDigest,CANONICAL_COLLECTION_RECEIPTS:documentPins};
 const reader=replaceValues(original.source,values);
 ensure(masked(reader,POLICY.constant_names)===masked(original.source,POLICY.constant_names),"Acceptance/control/history bytes changed.");
 ensure(sha256Utf8(masked(reader,POLICY.constant_names))===POLICY.masked_reader_sha256,"Outside-four-range digest differs.");
 ensure(replaceValues(reader,original.values)===original.source,"The complete original reader does not reconstruct.");
 const overlay=clone(baseOverlay);
 Object.assign(overlay,{source_bindings:bindings,expected_populations:counts,source_selectors:selected.source_selectors,installed_selectors:selected.installed_selectors,qualified_functions:selected.qualified_functions,test_blobs:selected.test_blobs,census_sha256:censusDigest,collection_receipts:documentPins});
 for(const value of Object.values(overlay.candidate))ensure(value===null,"A main candidate was bound prematurely.");
 const overlayRaw=JSON.stringify(overlay,null,2)+"\n",config=clone(baseConfig);
 config.source_blobs=Object.fromEntries(bindings.map(r=>[r.path,r.blob]));
 config.canonical_binding_overlay.sha256=sha256Utf8(overlayRaw);
 config.instruction="UNREADY_EXECUTION: exact source bindings and six actual collection receipts are reconciled at "+actual.reviewed_source.commit+". The final immutable main source/tree/run/job/attempt and artifact remain null. Do not launch an artifact read. Preserve all historical declarations and four census documents. Materialize the active config as this exact canonical config. Collection, source review and historical parser controls never qualify application execution, external models, dictionary quality or physical/manual acceptance.";
 for(const name of ["source_commit","source_tree","run_id","job_id","run_attempt"])ensure(config[name]===null,"Premature main execution target.");for(const value of Object.values(config.artifact))ensure(value===null,"Premature artifact binding.");
 const configRaw=JSON.stringify(config,null,2)+"\n",design=clone(baseDesign),readerRecord=POLICY.baseline_files.find(r=>r.path===POLICY.reader_path);
 design.historical_rebind_baseline={commit:POLICY.baseline_reader_commit,parent:baseDesign.parent,prior_reader:baseDesign.prior_reader,source_context:baseDesign.source_context,scope:baseDesign.scope,exact_source_delta:baseDesign.exact_source_delta,source_review:baseDesign.source_review,limits:baseDesign.limits};
 design.parent=actual.reviewed_source.commit;design.status="OBSERVED_COLLECTION_PINNED_MAIN_EXECUTION_UNBOUND";
 design.prior_reader={commit:POLICY.baseline_reader_commit,path:POLICY.reader_path,git_blob:readerRecord.blob,sha256:readerRecord.sha256,bytes:utf8Bytes(original.source)};
 design.current_reader={path:POLICY.reader_path,sha256:sha256Utf8(reader),bytes:utf8Bytes(reader)};
 design.scope={materialized_paths:16,replaced_literal_definitions:4,application_code_changed:false,workflow_changed:false,oracles_changed:false,census_documents_written:false,refs_changed:false,reader_launched:false};
 design.source_context={reviewed_source:actual.reviewed_source.commit,reviewed_tree:actual.reviewed_source.tree,main_blob:config.source_blobs[".github/workflows/carr-windows.yml"],v3_blob:config.source_blobs[POLICY.v3_path],actual_main_candidate:"UNBOUND",collection_complete:true,collection_provenance_snapshots:documentPins,collection_runs:selected.collection_receipts,collection_summaries:collectionStats,selected_census_sha256:censusDigest,observed_population_verification:{counts,source_executed_cases:sourceProjection.weighted,full_modules:Object.keys(full).length,full_cases:fullCases,full_qualified_owners:Object.keys(qualified).length,selected_paths:Object.keys(selected.test_blobs).length,complete_normalized_counters_match:true,exact_selected_digest:censusDigest,sequential_origins_match:true,three_outside_plan_probes_retained:true},runtime_acceptance:"NOT_RUN"};
 design.closed_map.final_git_and_sha256_pins="32 EXACT SOURCE BINDINGS AT "+actual.reviewed_source.commit;design.closed_map.current_source_bindings=bindings;
 design.exact_source_delta={baseline_reader_commit:POLICY.baseline_reader_commit,baseline_reader_sha256:readerRecord.sha256,changed_definitions:POLICY.constant_names.map(name=>({name,before_sha256:sha256Utf8(assignment(original.source,name).raw),after_sha256:sha256Utf8(assignment(reader,name).raw)})),outside_value_ranges_sha256:POLICY.masked_reader_sha256,complete_inverse_reconstructs_8f:true,all_acceptance_functions_control_bodies_and_historical_branches_byte_exact:true};
 design.limits={syntax_check:"NOT_RUN",parser_controls:"NOT_RUN_FOR_REBOUND_READER",artifact_read:"NOT_RUN",application_execution:"NOT_RUN",full_v3:"NOT_QUALIFIED",historical_pass_transfer:false};
 design.source_review={reader_predecessor:POLICY.baseline_reader_commit,this_successor:"Only four original literal values and corresponding current JSON declarations changed. Independent review remains required before use; no runtime claim.",retained_negative_controls:76,retained_positive_controls:15,current_binding_review:"PENDING_INDEPENDENT_REVIEW",current_actual_parser_controls:"NOT_RUN_FOR_REBOUND_READER"};
 design.materialization_required[0]="The four observed census documents already exist in the reviewed source tree at these exact Git/SHA256 bindings. This reader materialization does not create or rewrite them.";
 const designRaw=JSON.stringify(design,null,2)+"\n",outputs={};
 for(const path of POLICY.materialization_paths)if(path!==POLICY.active_config_path)outputs[path]=base[path];
 outputs[POLICY.reader_path]=reader;outputs[POLICY.canonical_config_path]=configRaw;outputs[POLICY.active_config_path]=configRaw;outputs[POLICY.overlay_path]=overlayRaw;outputs[POLICY.design_path]=designRaw;
 sameData(Object.keys(outputs).sort(),[...POLICY.materialization_paths].sort(),"Materialized file set differs.");
 const mutable=new Set([POLICY.reader_path,POLICY.canonical_config_path,POLICY.active_config_path,POLICY.overlay_path,POLICY.design_path]);
 for(const [path,raw]of Object.entries(outputs)){ensure(utf8Bytes(raw)<=POLICY.metadata_max_bytes,"An output needs a separately reviewed bound increase.");if(!mutable.has(path))ensure(raw===base[path],"Historical/workflow/wheel bytes changed.");}
 sameData(config.bounds,baseConfig.bounds,"Archive limits changed.");ensure(config.wheel_extension.sha256===sha256Utf8(outputs[POLICY.wheel_path]),"Wheel locator digest differs.");sameData(overlay.history_files,baseOverlay.history_files,"Historical declarations changed.");sameData(design.new_controls,baseDesign.new_controls,"Control declarations changed.");
 return {files:outputs,review:{status:"PREPARED_FOR_INDEPENDENT_SOURCE_REVIEW_NOT_EXECUTED",source_context:actual.reviewed_source,source_bindings:bindings,document_bindings:documentPins,execution_receipt_count:6,counts,source_executed_cases:sourceProjection.weighted,census_sha256:censusDigest,collections:collectionStats,outside_value_ranges_sha256:POLICY.masked_reader_sha256,constant_names:POLICY.constant_names,targets:{source_commit:null,source_tree:null,run_id:null,job_id:null,run_attempt:null,artifact:{id:null,name:null,bytes:null,sha256:null}},output_hashes:Object.fromEntries(Object.entries(outputs).map(([path,raw])=>[path,{blob:gitBlob(raw),sha256:sha256Utf8(raw),bytes:utf8Bytes(raw)}]))}};
}
return {inspectBaseline,checkHistoricalProjection,rebindReader,describe:()=>clone(POLICY)};
})()
