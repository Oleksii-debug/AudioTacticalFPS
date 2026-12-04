# Root review: Hy-MT3 source94 immutable carrier

This record admits only the exact source-only branch after durable readback. All execution and native quality remain unobserved at this checkpoint. The actual original source results must be reviewed before the separate native entrance.

```json
{
  "schema": "res09-hymt3-source94-root-review/1",
  "status": "ROOT_FULL_SOURCE_REVIEWED_SOURCE_ONLY_PUBLICATION_ADMITTED",
  "candidate": {
    "commit": "891a5496493811ea0352eacb3bc9800655d16a61",
    "tree": "d7b12e71e16e5c852a83818ca38c0e4f4557bd63",
    "parent": "96a14b5d016d0f1b97fa2d1932aca582e4a76dd3",
    "product": {
      "commit": "75d4627b800cc0f7119f0f2502f70cd2b807fa20",
      "tree": "cd689bd2e97574d2799fb43bac8a802de7345eaf",
      "source_tree": "832bfac916a5b0eb40007cdb0031b9f9670eab10",
      "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
      "ci_check_blob": "426cb9191f1a84710b2c0a5d4ddcad3766617e61"
    },
    "leaves": 3661,
    "product_parent_leaves_unchanged": 3655,
    "control_additions": 6
  },
  "execution": {
    "source": "NOT_RUN",
    "native": "NOT_RUN",
    "model_download": "NOT_RUN",
    "model_inference": "NOT_RUN",
    "app_build_install": "NOT_RUN",
    "provider_registration": "NOT_RUN",
    "quality_acceptance": "NOT_ACCEPTED"
  },
  "source_files": [
    {
      "path": ".github/workflows/res09-hymt3-qualification.yml",
      "git_blob": "761702b528b0be74f6e2dc8972fa2cc55896a47d",
      "sha256": "a5156c2750e6b74ba023711ec5117f29cd09be50b0fc0593830432e808e8546e",
      "bytes": 17170,
      "exact": true
    },
    {
      "path": "carr-library/docs/acceptance/HYMT3_SOURCE94_CONTROL_20261204.md",
      "git_blob": "2f0da672a972e238053a789be051c62f924d5b5d",
      "sha256": "fef7f13f5e76e699ddbff2deab5358974e555bf1805ef429a2c2fafb24c86fde",
      "bytes": 8334,
      "exact": true
    },
    {
      "path": "carr-library/docs/acceptance/hymt3-source94-trigger-audit-20261204.json",
      "git_blob": "7a3bca2c96792f9b77adfb42386cda10d92f1264",
      "sha256": "c647052b3db0588d1c8c8b0c541b783318273b8450830bea3609f686392da747",
      "bytes": 82679,
      "exact": true
    },
    {
      "path": "carr-library/scripts/qualify_res09_hymt3_receiver.py",
      "git_blob": "0b6cae0cafaeb02f7622ba436916bbf0e87d44f8",
      "sha256": "ecc595f65f8fa592861e718ba8046fa61ab9939426f2ce4b203d924202196744",
      "bytes": 48297,
      "exact": true
    },
    {
      "path": "carr-library/tests/packaging/test_hymt3_receiver.py",
      "git_blob": "a5616387ba177e7b68571d2dd5d017e636b9b803",
      "sha256": "cf522aea07f9ec89a0439f66109b28fb555a7b2b04cea193d1b492f597e84636",
      "bytes": 38276,
      "exact": true
    },
    {
      "path": "carr-library/tests/res09_hymt3_prospective_cases.json",
      "git_blob": "2386fe9090abdf3422b3cd4c24ca7dbad066e447",
      "sha256": "371cdb7b0b0c985eb2fc23a9fbfea6cdcb877b5488f0119aeaab1e05e01bdcf3",
      "bytes": 18273,
      "exact": true
    }
  ],
  "whole_methods": [
    {
      "path": "carr-library/tests/packaging/test_res09_hymt3_protocol.py",
      "count": 20,
      "pin": true,
      "manifest_exact": true
    },
    {
      "path": "carr-library/tests/test_res09_hymt3_model.py",
      "count": 24,
      "pin": true,
      "manifest_exact": true
    },
    {
      "path": "carr-library/tests/packaging/test_res09_hymt3_source_qualification.py",
      "count": 19,
      "pin": true,
      "manifest_exact": true
    },
    {
      "path": "carr-library/tests/loopback/test_hymt3_native_protocol.py",
      "count": 11,
      "pin": true,
      "manifest_exact": true
    },
    {
      "path": "carr-library/tests/packaging/test_res09_hymt3_recipes.py",
      "count": 10,
      "pin": true,
      "manifest_exact": true
    },
    {
      "path": "carr-library/tests/packaging/test_hymt3_receiver.py",
      "count": 10,
      "manifest_exact": true
    }
  ],
  "manifest": {
    "schema": "res09-hymt3-prospective-source/1",
    "product": {
      "commit": "75d4627b800cc0f7119f0f2502f70cd2b807fa20",
      "tree": "cd689bd2e97574d2799fb43bac8a802de7345eaf",
      "source_tree": "832bfac916a5b0eb40007cdb0031b9f9670eab10",
      "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
      "ci_check_blob": "426cb9191f1a84710b2c0a5d4ddcad3766617e61"
    },
    "counts": {
      "oracles": 10,
      "common": 73,
      "loopback": 11,
      "product_methods": 84,
      "all_methods": 94,
      "product_modules": 5,
      "controller_modules": 1,
      "linux": 94,
      "windows": 94
    },
    "groups": {
      "oracles": [
        "carr-library/tests/packaging/test_hymt3_receiver.py"
      ],
      "common": [
        "carr-library/tests/packaging/test_res09_hymt3_protocol.py",
        "carr-library/tests/test_res09_hymt3_model.py",
        "carr-library/tests/packaging/test_res09_hymt3_source_qualification.py",
        "carr-library/tests/packaging/test_res09_hymt3_recipes.py"
      ],
      "loopback": [
        "carr-library/tests/loopback/test_hymt3_native_protocol.py"
      ]
    },
    "modules": {
      "carr-library/tests/packaging/test_hymt3_receiver.py": {
        "checkout": "control",
        "ids": [
          "ReceiverOracles.test_direct_native_selection_cannot_bypass_any_original_source_receipt",
          "ReceiverOracles.test_exact_manifest_retains_all_84_product_and_ten_receiver_methods",
          "ReceiverOracles.test_finalization_reopens_original_nodes_logs_process_and_source_identity",
          "ReceiverOracles.test_native_cannot_drop_original_case_hide_refusal_or_promote_quality",
          "ReceiverOracles.test_native_command_failure_stays_primary_after_parent_framing_failure",
          "ReceiverOracles.test_native_requires_actual_source_runtime_owners_and_effective_loaded_eog",
          "ReceiverOracles.test_parent_frames_complete_source_bound_files_after_exact_settled_owner",
          "ReceiverOracles.test_parent_reopened_provenance_and_mutated_inventory_are_retained_without_admission",
          "ReceiverOracles.test_parent_requires_positive_exact_owner_before_any_evidence",
          "ReceiverOracles.test_real_whole_unittest_adapter_refuses_failure_skip_xfail_xpass_and_subtest"
        ]
      },
      "carr-library/tests/packaging/test_res09_hymt3_protocol.py": {
        "checkout": "product",
        "ids": [
          "HyMT3ProtocolContracts.test_admitted_tokens_and_completion_request_own_their_lists",
          "HyMT3ProtocolContracts.test_ambiguous_tokenizer_response_is_refused",
          "HyMT3ProtocolContracts.test_bounded_json_rejects_duplicates_nonfinite_invalid_utf8_and_overflow",
          "HyMT3ProtocolContracts.test_changed_missing_duplicate_or_untyped_metadata_cannot_admit_tokens",
          "HyMT3ProtocolContracts.test_changed_original_request_is_not_accepted_as_the_fixed_protocol",
          "HyMT3ProtocolContracts.test_complete_exact_prompt_completion_preserves_original_output",
          "HyMT3ProtocolContracts.test_completion_request_has_fixed_original_limits_and_sampling",
          "HyMT3ProtocolContracts.test_completion_settings_cannot_replace_fixed_sampling_or_stop_rules",
          "HyMT3ProtocolContracts.test_context_input_bound_is_exact_and_cannot_be_bypassed_with_boolean_ids",
          "HyMT3ProtocolContracts.test_extra_bos_eos_system_turn_and_invalid_token_shapes_are_refused",
          "HyMT3ProtocolContracts.test_identifier_multisets_are_checked_without_claiming_translation_quality",
          "HyMT3ProtocolContracts.test_incomplete_foreign_or_untyped_completion_outcomes_fail",
          "HyMT3ProtocolContracts.test_input_controls_empty_oversize_and_undeclared_directions_fail",
          "HyMT3ProtocolContracts.test_native_float32_sampling_receipts_are_admitted_without_tolerance",
          "HyMT3ProtocolContracts.test_native_tokenization_explicitly_uses_the_full_turn_without_auto_tokens",
          "HyMT3ProtocolContracts.test_nonfinite_or_negative_native_timings_are_refused",
          "HyMT3ProtocolContracts.test_official_single_user_prompt_preserves_complete_source_bytes",
          "HyMT3ProtocolContracts.test_original_token_counts_and_completion_budget_are_required",
          "HyMT3ProtocolContracts.test_processed_prompt_rejects_extra_bos_changed_source_or_wrong_template",
          "HyMT3ProtocolContracts.test_the_exact_single_dense_bpe_model_declaration_is_required"
        ]
      },
      "carr-library/tests/test_res09_hymt3_model.py": {
        "checkout": "product",
        "ids": [
          "Hy3ModelAdmissionTests.test_actual_print_info_grammar_records_full_raw_binary_hash",
          "Hy3ModelAdmissionTests.test_actual_string_bound_utf8_truncation_and_digest_refuse",
          "Hy3ModelAdmissionTests.test_all209_actual_control_rows_are_required_and_typed",
          "Hy3ModelAdmissionTests.test_ambiguous_roles_refuse_and_exact_native_harmony_exception_is_preserved",
          "Hy3ModelAdmissionTests.test_array_ranges_and_types_cannot_escape_the_old_header_caps",
          "Hy3ModelAdmissionTests.test_cancellation_after_final_data_is_preserved_and_reader_is_restored",
          "Hy3ModelAdmissionTests.test_complete128167_entry_classifier_retains_all_named_and_raw_special_ids",
          "Hy3ModelAdmissionTests.test_complete_header_array_and_byte_accounting_authorities_are_fixed",
          "Hy3ModelAdmissionTests.test_duplicate_effective_vocabulary_strings_including_empty_alias_refuse",
          "Hy3ModelAdmissionTests.test_exact_captured354_directory_and_metadata_are_admitted",
          "Hy3ModelAdmissionTests.test_existing_automatically_detected_eom_is_not_replaced",
          "Hy3ModelAdmissionTests.test_full_classifier_refuses_bad_last_type_piece_and_incomplete_arrays",
          "Hy3ModelAdmissionTests.test_full_tensor_rows_refuse_shape_type_offset_duplicate_and_omission",
          "Hy3ModelAdmissionTests.test_inspect_original_failure_survives_late_rewind_and_final_cancellation",
          "Hy3ModelAdmissionTests.test_inspect_uses_same_borrowed_reader_and_restores_after_success",
          "Hy3ModelAdmissionTests.test_last_vocabulary_entry_and_all_native_heuristic_matches_are_observed",
          "Hy3ModelAdmissionTests.test_native_eog_and_fim_superset_is_preserved_without_exact_hf_equivalence",
          "Hy3ModelAdmissionTests.test_old_hy2_eos_and_declared_eom_cannot_enter_hy3",
          "Hy3ModelAdmissionTests.test_only_absent_eom_maps_to_second_hf_eos_preserving_original_roles",
          "Hy3ModelAdmissionTests.test_original_read_error_survives_restore_failure_without_close",
          "Hy3ModelAdmissionTests.test_partial_forged_or_untyped_scan_receipts_are_refused",
          "Hy3ModelAdmissionTests.test_raw_dump_missing_duplicate_and_foreign_loaded_roles_are_refused",
          "Hy3ModelAdmissionTests.test_real_array_read_retains_position_and_authenticates_original_bytes",
          "Hy3ModelAdmissionTests.test_scalar_and_type_changes_including_captured_float_are_refused"
        ]
      },
      "carr-library/tests/packaging/test_res09_hymt3_source_qualification.py": {
        "checkout": "product",
        "ids": [
          "HyMT3ControllerContracts.test_authentic_originals_are_copied_before_first_fixed_transport_boundary",
          "HyMT3ControllerContracts.test_consent_refuses_before_source_or_download_mutation",
          "HyMT3ControllerContracts.test_current_source_admission_uses_exact_checkout_and_sanitized_git",
          "HyMT3ControllerContracts.test_exact_original_inspection_model_runtime_and_protocol_inputs_are_bound",
          "HyMT3ControllerContracts.test_final_hash_data_and_eof_observations_still_obey_cancellation",
          "HyMT3ControllerContracts.test_fixed_command_absent_eom_override_and_environment_preserve_all_budgets",
          "HyMT3ControllerContracts.test_observed_nonzero_stays_primary_across_log_and_receipt_retention_failures",
          "HyMT3ControllerContracts.test_original_frames_keep_raw_bytes_and_preserve_read_failure_through_close",
          "HyMT3ControllerContracts.test_parent_authority_waits_for_reader_close_and_retains_first_failure",
          "HyMT3ControllerContracts.test_parent_handoff_real_child_keeps_large_originals_out_of_ordinary_logs",
          "HyMT3ControllerContracts.test_parent_mode_failed_run_preserves_original_without_dumping_all_files",
          "HyMT3ControllerContracts.test_parent_pair_validation_is_quiet_and_still_refuses_changed_originals",
          "HyMT3ControllerContracts.test_pending_cleanup_retains_inputs_through_errors_and_interrupts",
          "HyMT3ControllerContracts.test_public_evidence_keeps_exact_original_metadata_and_refuses_binary_extra",
          "HyMT3ControllerContracts.test_quiescence_predicate_interrupt_keeps_original_input_and_logs_owned",
          "HyMT3ControllerContracts.test_quiet_and_failed_real_commands_keep_settlement_and_first_error",
          "HyMT3ControllerContracts.test_readiness_requires_owned_bind_loaded_tokens_and_live_server",
          "HyMT3ControllerContracts.test_real_spawn_failure_settles_before_retained_inputs_and_logs_close",
          "HyMT3ControllerContracts.test_tampered_original_metadata_and_disk_refuse_before_transport"
        ]
      },
      "carr-library/tests/packaging/test_res09_hymt3_recipes.py": {
        "checkout": "product",
        "ids": [
          "HyMT3RecipeContracts.test_actual_response_must_match_readme_recipe_and_original_request",
          "HyMT3RecipeContracts.test_changed_capped_and_nonordinary_recipe_inputs_are_refused",
          "HyMT3RecipeContracts.test_one_case_binds_recipe_and_actual_settings_without_adding_payload_metadata",
          "HyMT3RecipeContracts.test_owner_failure_preserves_recipe_input_originals_and_first_error",
          "HyMT3RecipeContracts.test_real_cli_and_probe_argv_keep_explicit_recipe_and_refuse_unknown",
          "HyMT3RecipeContracts.test_recipe_name_cannot_substitute_for_measured_sampling_or_stop_receipts",
          "HyMT3RecipeContracts.test_recipe_reader_retains_original_read_error_across_close_and_rejects_close_failure",
          "HyMT3RecipeContracts.test_requests_keep_exact_source_vector_readme_sampling_and_limits",
          "HyMT3RecipeContracts.test_single_pinned_recipe_keeps_readme_sampling_and_original_metadata_distinct",
          "HyMT3RecipeContracts.test_unknown_recipe_refuses_before_any_source_or_case_mutation"
        ]
      },
      "carr-library/tests/loopback/test_hymt3_native_protocol.py": {
        "checkout": "product",
        "ids": [
          "HyMT3LoopbackContracts.test_actual_ambiguous_tokenizer_refuses_before_any_completion",
          "HyMT3LoopbackContracts.test_actual_extra_raw_special_and_native_role_refuse_before_completion",
          "HyMT3LoopbackContracts.test_actual_oversized_and_malformed_response_keeps_observed_bytes",
          "HyMT3LoopbackContracts.test_actual_redirect_refuses_and_records_original_failure",
          "HyMT3LoopbackContracts.test_delayed_headers_body_and_partial_bytes_share_one_absolute_deadline",
          "HyMT3LoopbackContracts.test_identifier_refusal_retains_original_response_and_next_case",
          "HyMT3LoopbackContracts.test_original_frame_gate_refuses_missing_changed_or_duplicate_evidence",
          "HyMT3LoopbackContracts.test_post_read_deadline_refuses_late_data_and_eof_before_complete_receipt",
          "HyMT3LoopbackContracts.test_raw_write_and_close_faults_preserve_first_error_and_short_write",
          "HyMT3LoopbackContracts.test_real_http_all_96_cases_keep_raw_requests_outputs_and_no_references",
          "HyMT3LoopbackContracts.test_second_official_eos_inside_token_vector_stops_before_completion"
        ]
      }
    },
    "product_files": {
      "carr-library/scripts/res09_hymt3_protocol.py": "375ecceec345453044854d9f1b2d4bb77edb58f8",
      "carr-library/scripts/res09_hymt3_assets.py": "1b226a9318ba64d88baf7da5b26ffbdbd258f6b9",
      "carr-library/scripts/res09_hymt3_model.py": "24b0018594f4f77b414beeb13adbb94fe4fbdf17",
      "carr-library/scripts/res09_hymt3_gguf.py": "c49a13c4d8ca97d4300eb1038a545f14d8c0774d",
      "carr-library/scripts/res09_hymt3_runtime_probe.py": "1bc046d4e5beb59576167bd408b85988474e05d3",
      "carr-library/scripts/qualify_res09_hymt3_source.py": "25a320c3aceeac0c4b44b1ced26848b268e88311",
      "carr-library/tests/packaging/test_res09_hymt3_protocol.py": "83aa78302ec2cbc1b03f986c764733f18ffb62fb",
      "carr-library/tests/test_res09_hymt3_model.py": "e671d2af84740639ea167e024b4ca6b98faf8aa2",
      "carr-library/tests/packaging/test_res09_hymt3_source_qualification.py": "979f03e0454d4cbd80e8511bb3d67820c52381d4",
      "carr-library/tests/loopback/test_hymt3_native_protocol.py": "e75bd105f79b06ff6c27c48a958c30c88cb69762",
      "carr-library/packaging/setup_local_model.py": "4368425132eb7ac37d9b7e6fd3889ea1f71b1982",
      "carr-library/scripts/ci_check.py": "426cb9191f1a84710b2c0a5d4ddcad3766617e61",
      "carr-library/scripts/res09_quality_cases.py": "38e65befbed5872258cb8a0da12fa882f98d9a25",
      "carr-library/scripts/res09_hplt_holdout.json": "2062a6b23edb2fb83cb5b75413ceeb422468dd7b",
      "carr-library/scripts/res09_translategemma_holdout.json": "d0a7658c7528708076f9476f6c97a873d688d91b",
      "carr-library/packaging/hymt3-qualification/source-lock.json": "b5698e79180eb75efa6246fa672d08760013e68d",
      "carr-library/packaging/hymt3-qualification/requirements.lock": "4efd2832ccdc23930b42244044bc2dea9a5d8fb4",
      "carr-library/packaging/hymt3-qualification/evaluation-recipes.json": "2f9566e628cf6c59d37ee109f9a4ea16bbf0244a",
      "carr-library/tests/packaging/test_res09_hymt3_recipes.py": "4fd733d82da7ab570b2ad54b23c9485321fc19d3",
      "carr-library/tests/fixtures/hymt3/gguf-observation-original.json": "33967849010e1c4e10e847a80013d5c78e4f87a8",
      "carr-library/packaging/hymt3-qualification/originals/hf/base/LICENSE.txt": "7a3099d9e85efe74232548b47874c3fafe71c96c",
      "carr-library/packaging/hymt3-qualification/originals/hf/base/README.md": "08571c1adfd84b3597fb1978325ab4b1bafad11e",
      "carr-library/packaging/hymt3-qualification/originals/hf/base/chat_template.jinja": "cfa52f550c16e3be14adcf73aa87454840365af2",
      "carr-library/packaging/hymt3-qualification/originals/hf/base/config.json": "33721a59fe602c4f126fd8e8c93a6598da3657ca",
      "carr-library/packaging/hymt3-qualification/originals/hf/base/generation_config.json": "6029032f51d6ae962d02e6e291144c1a512ddf94",
      "carr-library/packaging/hymt3-qualification/originals/hf/base/special_tokens_map.json": "69616c3ce4f112e9b3b7e24bc0b3cfb6e8a85ad0",
      "carr-library/packaging/hymt3-qualification/originals/hf/base/tokenizer_config.json": "35aaca5bec41602707a6a10c46faa419ddb2b6ab",
      "carr-library/packaging/hymt3-qualification/originals/hf/gguf/Hy-MT3-7B-Q8_0.gguf.lfs-pointer.txt": "1c139e2b2e90345aa9d71a78292ec1c1a5061a78",
      "carr-library/packaging/hymt3-qualification/originals/hf/gguf/LICENSE.txt": "7a3099d9e85efe74232548b47874c3fafe71c96c",
      "carr-library/packaging/hymt3-qualification/originals/hf/gguf/README.md": "35287e2b457916b76fb3c65d30f715fe38035b32",
      "carr-library/packaging/hymt3-qualification/originals/inspection.json": "f4db665fa18ad56b9fac6d649181b7a6114bddee",
      "carr-library/packaging/hymt3-qualification/originals/runtime-inventory.json": "5b37a788203261de66a7b517e497de629441c2fa",
      "carr-library/packaging/hymt3-qualification/originals/runtime-notices/LICENSE-curl": "ecaca48e687318a3a5be6e6b7bef37a3c0470d9c",
      "carr-library/packaging/hymt3-qualification/originals/runtime-notices/LICENSE-httplib": "d95fc43e8f9fdb98e4fb550273545542d44bae6d",
      "carr-library/packaging/hymt3-qualification/originals/runtime-notices/LICENSE-jsonhpp": "7ea9a8d4f9a81081a69dd151581b3aa93c33f79d",
      "carr-library/packaging/hymt3-qualification/originals/runtime-notices/LICENSE-linenoise": "455160f181435bfd84c1923352e4a41e69cc2941",
      "carr-library/packaging/hymt3-qualification/originals/runtime-source/LLAMA_LICENSE.txt": "acb96ce78e0486e9dc7602cdcdd2f491c34f335a"
    },
    "compiled_product": [
      "carr-library/scripts/res09_hymt3_protocol.py",
      "carr-library/scripts/res09_hymt3_assets.py",
      "carr-library/scripts/res09_hymt3_model.py",
      "carr-library/scripts/res09_hymt3_gguf.py",
      "carr-library/scripts/res09_hymt3_runtime_probe.py",
      "carr-library/scripts/qualify_res09_hymt3_source.py",
      "carr-library/tests/packaging/test_res09_hymt3_protocol.py",
      "carr-library/tests/test_res09_hymt3_model.py",
      "carr-library/tests/packaging/test_res09_hymt3_source_qualification.py",
      "carr-library/tests/loopback/test_hymt3_native_protocol.py",
      "carr-library/packaging/setup_local_model.py",
      "carr-library/scripts/ci_check.py",
      "carr-library/scripts/res09_quality_cases.py",
      "carr-library/tests/packaging/test_res09_hymt3_recipes.py"
    ],
    "compiled_control": [
      "carr-library/scripts/qualify_res09_hymt3_receiver.py",
      "carr-library/tests/packaging/test_hymt3_receiver.py"
    ],
    "runtime": {
      "python": "3.11.18",
      "bits": 64,
      "dependency": "filelock==3.29.0",
      "per_module_seconds": 600,
      "network_policy_blob": "426cb9191f1a84710b2c0a5d4ddcad3766617e61"
    },
    "native_scope": {
      "cases": 96,
      "source_gate": "Five complete Hy3 product modules84 and complete receiver10 on both platforms. Exact current75 app source is unchanged. Native entrance remains separately reviewed and unexecuted.",
      "model_weights": "NOT_DOWNLOADED_BY_THIS_CARRIER",
      "native": "NOT_RUN",
      "quality_acceptance": "NOT_ACCEPTED",
      "evaluation_recipe": "hymt3-readme-hf-dual-eos-absent-eom-v1",
      "raw_header_authority": "3b2147045f9c0bea3cdbb85dc8c7026d4006e042",
      "recipe_source_authority": "1996b5896e0c4da43f1fdb476c9bffc61fc2f3f5"
    },
    "evaluation_recipe": {
      "id": "hymt3-readme-hf-dual-eos-absent-eom-v1",
      "label": "Hy3 README sampling + HF dual-EOS via absent-EOM mapping",
      "sampling": {
        "temperature": 0.7,
        "seed": 42,
        "top_k": 20,
        "top_p": 0.6,
        "min_p": 0,
        "repeat_penalty": 1.05,
        "presence_penalty": 0,
        "frequency_penalty": 0,
        "repeat_last_n": 2048
      },
      "default_recipe": "hymt3-readme-hf-dual-eos-absent-eom-v1",
      "baseline_source_lock_sha256": "286a5de22bcf37ab47efccd59a637035f36d4bdb18e1b21b8b97f3458ce5f135",
      "input": {
        "path": "carr-library/packaging/hymt3-qualification/evaluation-recipes.json",
        "bytes": 769,
        "sha256": "478e6e23fcdd996c607e9f48e1fbeb57da32a9964037541708936e9005da227f"
      },
      "quality_acceptance": "NOT_ACCEPTED"
    }
  },
  "source_review": {
    "basis": "Root independently read complete new product adapter, all24 model tests and all10 recipe tests; complete inherited parser; exhaustive namespace-normalized owner/probe/assets/protocol and other whole-test changes against accepted Hy2 originals. Root read complete new workflow, final receiver changes against complete accepted donor, all10 receiver methods and final correction. Original files were fetched from exact Git blobs, and all manifests/tree mappings independently checked.",
    "product_modules": "20 protocol +24 model +19 owner +10 recipe +11 loopback =84. Old Hy2 raw-EOS12 replaced by model24; one owner method added; greedy loopback method replaced by actual extra-special/native-role refusal. No unchanged81 assertion.",
    "metadata_authority": "5729995507329fbbfa8fde7e36028e68045ea4aa; root b616d0991c3e47b335c59576b2bdaaa4ea0314fc",
    "whole_model_inert_authority": "3b2147045f9c0bea3cdbb85dc8c7026d4006e042; model8725748608B SHA256 f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849; all354 tensors and209 original specials rechecked, no runtime execution",
    "recipe_decision": "1996b5896e0c4da43f1fdb476c9bffc61fc2f3f5",
    "live_admission": "Same authenticated held model reader supplies inert header and complete vocabulary scan; full expected native EOG heuristic and absent-EOM mapping derived before runtime. Original BOS/EOS/EOT preserved. Raw GGUF pre=hunyuan and clean_spaces=true are distinct from pinned b6099 effective HUNYUAN false.",
    "post_settlement_readmission": "Original metadata bytes and all four raw loaded-token snapshots are byte/SHA-bound to qualification and closed file inventory. Recomputed expected plan uses pinned adapter. Reparsed complete native EOG includes every actual named/role heuristic; synthetic fourth-EOG90 refusal prevents fixed-three assumption.",
    "first_error_correction": "Final two-file delta replaces five new raw reopens with existing preserving reader. Two finite ordinary-file subcases preserve original read error across real-descriptor close and subsequent parent framing failure, assert one close and no admission, and require settled owner before these reads.",
    "peer": "Omni independently reviewed complete native_contract/run_native/whole10 tests and re-read final891a two-file delta; specific read/close finding closed. Peer review is source-only, not execution.",
    "unchanged_current_application": "src832bfac916a5b0eb40007cdb0031b9f9670eab10; bootstrapf0122ae5349f55ccf39137ca85961e230bfc2212; ci426cb9191f1a84710b2c0a5d4ddcad3766617e61. No provider/app source edits."
  },
  "workflow_review": {
    "workflow_blob": "761702b528b0be74f6e2dc8972fa2cc55896a47d",
    "total": 65,
    "inherited": 64,
    "new_on": "on:\n  push:\n    branches:\n      - verification/res09-hymt3-qualification-source-20261204\n      - verification/res09-hymt3-qualification-native-20261204",
    "all_actual_on_blocks_checked": true,
    "inherited_binding": "Every inherited workflow full Git blob, SHA256, byte length and actual on block matches previously root-read originals. Full65 source audit retained as7a3bca2c96792f9b77adfb42386cda10d92f1264.",
    "checks": [
      {
        "path": ".github/workflows/carr-audio.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-bibliography.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-capacity.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-large-sources.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-managed-update.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-musicgen-qualification.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-publication.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-sync.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-trusted-client.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-v3-contracts.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/carr-windows.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res01-omnivoice-receiver-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res01-openvoice-pcm-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res01-voiceworkshop-pcm-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res02-nvda-source-runtime.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res02-real-piper-runtime.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res02-source-reading.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res03-budget-recovery.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res03-crash-recovery.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res03-guard-reconcile.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res03-rf64-boundary.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res03-source-audio.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res03-two-hour-pcm.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res04-studio-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res05-exact-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res05-windows-native-library.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res06-real-piper-director.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res07-der-oracle.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res07-native-diarization.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res07-public-windows-runtime.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res07-source-qualification.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res08-source-qualification.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res09-madlad-diagnostic.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res09-quality-receiver.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res09-qwen-admission.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res09-windows-local-model.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res09-wire-literals-receiver.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res10-private-package-qualification.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res10-product-qualification.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res10-selected-converters.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res10-stopped-import-recovery.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res11-accessibility-provider-runtime.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res11-acquisition-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res11-bibliographic-edition-runtime.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res11-convergence-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res11-selected-edition-runtime.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-bootstrap-maintenance-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-configured-https-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-current-receiver-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-delivery-admission-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-license-receiver-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-native-bootstrap-qualification.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-native-pdfium-provenance.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-native-receipt-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-provider-receiver-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-source-trust.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-update-path-publication-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res14-windows-egress.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res15-integrated-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/resonance-academic-migration.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/resonance-composed-source.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/resonance-first-party-build.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/resonance-source-runtime.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/resonance-windows-nvda.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "matches": true,
        "downstream": true
      },
      {
        "path": ".github/workflows/res09-hymt3-qualification.yml",
        "blob": true,
        "bytes": true,
        "sha": true,
        "on": true,
        "branches": true,
        "sole": true
      }
    ],
    "permissions": "contents:read",
    "actions": {
      "checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
      "setup_python": "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",
      "upload_artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9"
    },
    "source_runtime": "Linux bootstrap CPython3.11.18; Windows bootstrap3.11.9 downloads exact3.11.18 standalone archive under existing bounded extraction. Both actual source gates require isolated64bit3.11.18 fresh venv/filelock3.29.0. Application uninstalled and absent before imports.",
    "whole_module_budget_seconds": 600,
    "job_minutes": {
      "linux": 75,
      "windows": 340
    },
    "native_step_minutes": 245,
    "native_exact_ref_gate": true,
    "native_source_prerequisites": [
      "identity",
      "oracles",
      "common",
      "loopback",
      "source_final"
    ],
    "fixed_input_disk_requirement_bytes": 9315934415,
    "disk_arithmetic": {
      "model": 8725748608,
      "runtime_archive": 14492619,
      "runtime_expanded": 38621455,
      "small_originals": 200821,
      "reserve": 536870912
    },
    "resource_semantics": "Actual free disk is checked before acquisition. Windows before/after resource snapshots are observations, not peak memory or a fit guarantee.",
    "retention": "Mandatory original artifact on native literal; optional duplicate of source frames on source literal. Native source/text/JSON/log originals only, excluding model/runtime binaries. Future recovery binds actual terminal producer/schema/archive; no second inference for recovery."
  },
  "fresh_prepublication": {
    "source_ref": "ABSENT_404",
    "native_ref": "ABSENT_404",
    "source_all_state_prs": [],
    "native_all_state_prs": [],
    "public_main": "576c60ad86bae377cf5645908ad18e2c86aa72b8",
    "main_unchanged": true
  },
  "publication": {
    "source_literal": "verification/res09-hymt3-qualification-source-20261204",
    "native_literal": "verification/res09-hymt3-qualification-native-20261204",
    "source": "ADMITTED_AFTER_ROOT_REVIEW_DOCUMENT_READBACK",
    "native": "NOT_ADMITTED_PENDING_BOTH_ACTUAL94_ORIGINALS_AND_SEPARATE_ROOT_REVIEW",
    "no_pr": true
  },
  "limits": "Source preparation authorizes no translation-quality, installed-runtime, accessibility, private-installer or final-product claim. Private Actions before-step blockage remains unresolved and is not retried here."
}
```
