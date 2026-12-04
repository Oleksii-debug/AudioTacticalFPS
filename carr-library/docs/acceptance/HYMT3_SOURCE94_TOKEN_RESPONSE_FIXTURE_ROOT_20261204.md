# Root review: exact source94 response-file fixture correction

The actual failure on both operating systems was a new test reading the wrong existing response filename. Root verified the complete test-only product delta and the corresponding source-control pin/branch delta. This record admits only a fresh source run; the prior failed run remains immutable and the native entrance remains unpublished.

```json
{
  "schema": "res09-hymt3-source94-fixture-root-review/1",
  "status": "SOURCE_ONLY_PUBLICATION_ADMITTED_AFTER_EXACT_READBACK",
  "candidate": {
    "commit": "149930d6133ab5bf2fbcda19ac63f480f4e47716",
    "tree": "e0a5dbe9692251dabfbc74816de29748669bc606",
    "parent": "019588de049396f48b4eff0aa8101f3d9fc8e7f9",
    "leaves": 3663,
    "delta": "Four scoped control blob replacements and one explanatory note; other3658 old leaves unchanged."
  },
  "product": {
    "commit": "d5849eb878a165af5b0c29e10a7204253796c6fa",
    "tree": "8c36dba0a83123d72825ad9ae5fbd96689877d42",
    "parent": "75d4627b800cc0f7119f0f2502f70cd2b807fa20",
    "leaves": 3655,
    "only_changed_path": "carr-library/tests/loopback/test_hymt3_native_protocol.py",
    "old_blob": "e75bd105f79b06ff6c27c48a958c30c88cb69762",
    "new_blob": "cd967c5b4e84d1355fe71605cef577485c9da5c0",
    "bytes": 23364,
    "sha256": "c9421fd665cb31ad0383c0957bb8dd1d13d35eb855cf7585edeaae90667ad854",
    "exact_change": "One filename substitution tokenize.response.json → token_without.response.json; all11 method IDs and other code identical."
  },
  "actual_failed_originals": {
    "run": 47360095245,
    "attempt": 1,
    "linux_job": 145134987439,
    "windows_job": 145134986844,
    "proof": "15d6cd58704644fc32335174f5e1b9ec105ce6cf",
    "proof_tree": "a009f85da79a5b60b91e99eaf522ba6f62e35543",
    "root_note": "a710c1426aa8d994a2152b823e55f8bdba993009",
    "outcome": "Each OS93 literalPASS nodes plus same one failed method with two FileNotFoundError subtests; complete original logs and29 framed files each retained/read back. No native execution.",
    "linux_container": "4950caee054152392fc09a00c63bc10d07600ea9",
    "windows_container": "fee3947752cd3fbde90643642758711751fd4a2d"
  },
  "review_basis": {
    "complete_source": "Prior root full review694ed9b81788d1f5e4e51c3726b6337b6fb0b834 on019588 remains the unchanged source basis. Root independently read every exact successor diff and full new note/audit, fetched actual product/control trees, and recomputed all changed blob identities.",
    "producer": "Probe1bc046d4e5beb59576167bd408b85988474e05d3 one_case uses label token_without; Exchange retains label.response.json; existing refusal test already uses token_without.response.json.",
    "test_semantics": "Still executes the real finite local /tokenize exchange, refuses raw-special/native-EOG128166 before completion, reads actual returned response, and requires no completion request. No expected result is weakened.",
    "control": "Only product commit/tree in receiver; only product commit/tree/test pin in manifest; only product/manifest/branch literals in workflow. Receiver whole10 module a5616387ba177e7b68571d2dd5d017e636b9b803 unchanged.",
    "fixed_scope": "All94 complete method IDs,37 selected file pins,16 compile paths, actual3.11.18/filelock3.29.0 source gates,96 model cases, model/runtime/prompt/recipe/EOM and all budgets unchanged. Source app832b/bootstrapf012/currentci426 remain unchanged."
  },
  "checks": {
    "manifest_exact_three_fields": true,
    "product_pins": true,
    "pin_count": 37,
    "compiled16": 16,
    "whole94": 94,
    "receiver_tests_unchanged": true,
    "sources": [
      {
        "path": ".github/workflows/res09-hymt3-qualification.yml",
        "bytes": 17202,
        "sha256": "0936fdcadf78983679b093f40fe1ef548c4f9da7b309a14b581114ef666960b6",
        "git_blob": "68db3edf6d58b618df3d173f8afc2f03fc97d306",
        "exact": true
      },
      {
        "path": "carr-library/docs/acceptance/HYMT3_SOURCE94_TOKEN_RESPONSE_FIXTURE_20261204.md",
        "bytes": 4138,
        "sha256": "d9c32acb5d76b2593fe0fc8dedbeb9bcbff82c83813ddb8ac5b883af657283fe",
        "git_blob": "be36370e2a660759281ab89ef57c47375461a059",
        "exact": true
      },
      {
        "path": "carr-library/docs/acceptance/hymt3-source94-trigger-audit-20261204.json",
        "bytes": 82999,
        "sha256": "c1f5e8de4d3a03bc5fe6edfe66ccd7104af5cbbc401b975a9688e87c77ddad7d",
        "git_blob": "0cd4154ea5879d85561855ffbf9c79f166cb4ccb",
        "exact": true
      },
      {
        "path": "carr-library/scripts/qualify_res09_hymt3_receiver.py",
        "bytes": 48297,
        "sha256": "56778ac9a95cdd59b9583393193efb05a3de7aa9510dfe847945de3eac0b539e",
        "git_blob": "729a10af7afb8ee4d7ae93968cc41b2085346c27",
        "exact": true
      },
      {
        "path": "carr-library/tests/res09_hymt3_prospective_cases.json",
        "bytes": 18273,
        "sha256": "4142fcd0eb2e55aeb09ddd82b1ea3ff6994018c7bdd15d8fda4c11547573b91c",
        "git_blob": "37beae1b221358788aa6eb2492cfd2598fc4cf71",
        "exact": true
      }
    ],
    "triggers": [
      {
        "path": ".github/workflows/carr-audio.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-bibliography.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-capacity.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-large-sources.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-managed-update.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-musicgen-qualification.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-publication.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-sync.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-trusted-client.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-v3-contracts.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/carr-windows.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res01-omnivoice-receiver-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res01-openvoice-pcm-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res01-voiceworkshop-pcm-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res02-nvda-source-runtime.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res02-real-piper-runtime.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res02-source-reading.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res03-budget-recovery.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res03-crash-recovery.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res03-guard-reconcile.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res03-rf64-boundary.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res03-source-audio.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res03-two-hour-pcm.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res04-studio-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res05-exact-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res05-windows-native-library.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res06-real-piper-director.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res07-der-oracle.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res07-native-diarization.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res07-public-windows-runtime.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res07-source-qualification.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res08-source-qualification.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res09-madlad-diagnostic.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res09-quality-receiver.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res09-qwen-admission.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res09-windows-local-model.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res09-wire-literals-receiver.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res10-private-package-qualification.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res10-product-qualification.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res10-selected-converters.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res10-stopped-import-recovery.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res11-accessibility-provider-runtime.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res11-acquisition-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res11-bibliographic-edition-runtime.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res11-convergence-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res11-selected-edition-runtime.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-bootstrap-maintenance-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-configured-https-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-current-receiver-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-delivery-admission-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-license-receiver-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-native-bootstrap-qualification.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-native-pdfium-provenance.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-native-receipt-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-provider-receiver-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-source-trust.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-update-path-publication-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res14-windows-egress.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res15-integrated-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/resonance-academic-migration.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/resonance-composed-source.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/resonance-first-party-build.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/resonance-source-runtime.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/resonance-windows-nvda.yml",
        "exact": true,
        "no_match": true
      },
      {
        "path": ".github/workflows/res09-hymt3-qualification.yml",
        "exact": true,
        "source_and_native": true,
        "events": true
      }
    ],
    "actual_workflows": 65
  },
  "trigger_closure": {
    "actual_workflows": 65,
    "inherited": 64,
    "full_audit_blob": "0cd4154ea5879d85561855ffbf9c79f166cb4ccb",
    "old64": "All prior complete on blocks/bytes/hashes unchanged, no match to new literal pair.",
    "new_on": "on:\n  push:\n    branches:\n      - verification/res09-hymt3-qualification-fixture-source-20261204\n      - verification/res09-hymt3-qualification-fixture-native-20261204",
    "no_downstream": true,
    "native_guard": "Exact separate native ref, Windows only, and all five successful whole source phases.",
    "permissions": "contents:read"
  },
  "fresh": {
    "source_ref": "ABSENT_404",
    "native_ref": "ABSENT_404",
    "source_all_state_prs": [],
    "native_all_state_prs": [],
    "main": "576c60ad86bae377cf5645908ad18e2c86aa72b8",
    "failed_source_unchanged": "019588de049396f48b4eff0aa8101f3d9fc8e7f9"
  },
  "publication": {
    "source_literal": "verification/res09-hymt3-qualification-fixture-source-20261204",
    "native_literal": "verification/res09-hymt3-qualification-fixture-native-20261204",
    "source": "ADMITTED",
    "native": "NOT_ADMITTED_BEFORE_BOTH_COMPLETE_ACTUAL94_ORIGINALS",
    "no_pr": true
  },
  "state": {
    "source94": "NOT_RUN_FOR_THIS_CORRECTION",
    "model_download": "NOT_RUN",
    "model_inference": "NOT_RUN",
    "build_install": "NOT_RUN",
    "provider_registration": "NOT_RUN",
    "quality_acceptance": "NOT_ACCEPTED"
  }
}
```
