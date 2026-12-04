# Fixed OmniVoice model-notice capture

## Exact scope

This read-only data receiver captures original notices for Serveurperso/OmniVoice-GGUF revision 361609388ae572a820d085185bbbe2a2aac4b30e. It requests the exact revision API info and top-level tree before and after collection, then README.md and any ordinary small notice file actually present in the fixed filename allowlist below. It requests no GGUF body, model/runtime archive, executable or upstream linked repository.

The prospective branch is verification/res14-omnivoice-model-notices-20261204. The final candidate must be a direct child of b616d0991c3e47b335c59576b2bdaaa4ea0314fc, tree 5473152dec078c3f7e1fedeb89f5bf8b83bfba98. The source guard retains application source tree 1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c and original 96-case corpus blob 38e65befbed5872258cb8a0da12fa882f98d9a25. The inherited source and metadata evidence do not establish delivery, runtime or legal clearance for this separate notice collection.

## Original declarations and remaining gap

Primary research pages:

- https://huggingface.co/Serveurperso/OmniVoice-GGUF/tree/361609388ae572a820d085185bbbe2a2aac4b30e
- https://huggingface.co/Serveurperso/OmniVoice-GGUF/blob/361609388ae572a820d085185bbbe2a2aac4b30e/README.md

The rendered pinned tree observed during preparation lists .gitattributes, README.md and eight GGUF files, without a separate license/use-notice file. The rendered pinned README exposes Apache-2.0 front matter while the surrounding current repository header displays CC-BY-NC-4.0. These page observations motivate raw original capture; they are neither raw-byte authority nor a legal determination.

The actual revision API card metadata and original README license lines are retained separately, including disagreement. The collector does not replace either declaration, follow links for substitute license text, interpret received YAML or assert that a model is redistributable. Absent optional filenames remain explicit. The full original API responses remain data, including unselected weight metadata; no weight or LFS pointer body is requested.

Only the following exact top-level names can be requested:

- README.md, which must exist.
- LICENSE, LICENSE.txt, LICENSE.md, LICENSE-MODEL.
- NOTICE, NOTICE.txt, NOTICE.md.
- USE_POLICY.md, USE_RESTRICTIONS.md, ACCEPTABLE_USE_POLICY.md, MODEL_LICENSE.txt.

Each selected row must be an ordinary Git file, with exact 40-character Git blob identity and a typed positive length no greater than 256 KiB. Received bytes must match that original length and Git blob, decode as strict UTF-8, and contain neither NUL nor an LFS pointer. The result also records SHA-256. Other tree-listed paths remain in the original tree and are never fetched.

## Ownership, transport and evidence

The existing reviewed metadata receiver supplies unchanged implementations of require, retain, decode, NoRedirect, read_bounded, consume, git_blob, source_identity, retain_original, emit_original and error_record. The frame emitter changes only its fixed prefix. The new acquisition dispatcher restricts this reused transport to the exact public Hugging Face URLs and does not copy or inspect credentials.

The limits remain a 300-second cooperative collection deadline, 25-second HTTP timeout, 1 MiB per API response, 256 KiB per notice, 8 MiB for all retained originals, 256 top-level entries, 6,144-byte data chunks and 16,384-byte individual frames. The cooperative deadline is not presented as an absolute per-socket deadline. The workflow also has finite source, capture and job bounds.

Redirects are admitted only once from an allowlisted raw notice URL to the same repository, revision and filename on Hugging Face's resolve-cache route. API redirects, foreign hosts, changed names/revisions, credentials, fragments, second redirects, range responses, compressed responses and pagination are refused. Environment proxies are disabled for these requests.

All received API/notice bytes enter bounded original retention before decoding or content-identity checks. Source identity is checked before and after. The original error remains first if response close, final source admission or later frame publication also fails. Original partial capture remains available on a refusal. Successful framing uses the RES14_OMNIVOICE_NOTICES prefix with file/data/complete records and the notice-capture-complete footer; capture.json has schema resonance-omnivoice-pinned-model-notices/1.

The result status CAPTURED_ORIGINALS describes only this collection. Legal clearance, redistribution rights and delivery clearance remain NOT_ESTABLISHED. Model download, runtime download and native execution remain NOT_RUN; received-code execution is NEVER.

## Complete source gate

The workflow compiles both complete Python files before import, creates a new CPython 3.11.9 standard-library-only environment with --without-pip, and runs the entire 20-method module with verbose output. No pip, third-party test runner or optional tests are installed. A passing source receipt requires all 20 tests, zero failures, errors, skips, expected failures or unexpected successes, and equal exact source identities before and after. All test network responses and model metadata are inert fixtures.

The full module exercises public revision/type checks; tree-only allowlist selection; absent or malformed notices; canonical paths/duplicates/entry caps; exact length/Git identity/UTF-8/non-LFS admission; retained conflicting declarations; changed final revision/tree/card; irrelevant API counter changes; original rejected bytes; token/proxy exclusion; exact redirect ownership and second-hop refusal; response status/encoding/range/pagination/size; deadline/read/close first errors; duplicate/non-finite JSON and aggregate retention limits; literal README declaration capture; complete frame reconstruction; primary failure across source and publication errors; real source-guard argument/environment construction; final-source refusal; and absence of any acquisition-side process or received-code execution.

The selected whole-module identifiers are:

- omnivoice_notice_contracts.NoticeContracts.test_changed_after_revision_tree_or_card_is_retained_and_refused
- omnivoice_notice_contracts.NoticeContracts.test_changed_final_source_retains_original_capture_and_marks_failure
- omnivoice_notice_contracts.NoticeContracts.test_complete_capture_preserves_disagreeing_api_and_readme_declarations
- omnivoice_notice_contracts.NoticeContracts.test_complete_collection_performs_no_process_or_received_code_execution
- omnivoice_notice_contracts.NoticeContracts.test_duplicate_nonfinite_json_and_complete_retention_caps_refuse
- omnivoice_notice_contracts.NoticeContracts.test_exact_public_revision_is_bound_without_inferring_license_clearance
- omnivoice_notice_contracts.NoticeContracts.test_exact_raw_notice_redirect_closes_original_and_refuses_second_or_foreign_hop
- omnivoice_notice_contracts.NoticeContracts.test_fixed_transport_never_copies_tokens_or_proxy_settings_to_hf
- omnivoice_notice_contracts.NoticeContracts.test_irrelevant_api_counter_change_is_original_data_not_a_false_binding_change
- omnivoice_notice_contracts.NoticeContracts.test_missing_readme_and_nonordinary_notice_metadata_are_refused
- omnivoice_notice_contracts.NoticeContracts.test_notice_original_git_blob_length_utf8_and_non_lfs_identity
- omnivoice_notice_contracts.NoticeContracts.test_only_tree_listed_small_allowlisted_notices_are_selected
- omnivoice_notice_contracts.NoticeContracts.test_original_failure_remains_first_across_source_and_all_emission_failures
- omnivoice_notice_contracts.NoticeContracts.test_original_primary_frames_roundtrip_and_footer_never_promote_rights
- omnivoice_notice_contracts.NoticeContracts.test_readme_front_matter_stays_original_lines_without_yaml_or_instruction_execution
- omnivoice_notice_contracts.NoticeContracts.test_rejected_notice_bytes_are_retained_before_original_identity_refusal
- omnivoice_notice_contracts.NoticeContracts.test_response_deadline_and_primary_read_error_survive_close_error
- omnivoice_notice_contracts.NoticeContracts.test_source_identity_enforces_exact_parent_and_sanitized_read_only_git
- omnivoice_notice_contracts.NoticeContracts.test_status_encoding_ranges_pagination_and_oversized_responses_refuse_and_close
- omnivoice_notice_contracts.NoticeContracts.test_tree_duplicates_noncanonical_paths_and_entry_caps_are_refused

## Workflow and publication boundary

The workflow uses contents: read and an exact repository/ref job guard. The source step is bounded at 120 seconds, capture at 360 seconds and job at 600 seconds. Existing immutable checkout/setup-python/upload-artifact action pins are retained. Both complete source and capture primary logs are streamed to the job primary; the optional artifact holds copies of those same two text logs for 14 days and is not the sole evidence route.

The accompanying trigger audit carries forward the 66 exact inherited workflow path/blob/byte identities and actual on blocks, independently reviewed in root header review f62b71ffc26ceeadc789f56fca673531fb934d1e. It evaluates those blocks against this different literal: no inherited push or automatic completion receiver matches. The sole new push receiver is this notice workflow. No reusable workflow is invoked. Total workflow inventory is 67.

This final preparation has not executed source tests or collection, and creates no ref or PR. Root must review all five exact added files, inherited source preservation, actual trigger closure and fresh ref/PR state before any publication. There is no model, header, inference, application build/install or product/provider modification in this receiver.
