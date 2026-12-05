# Unbound source expectation freezer and consumer data renderer

This utility prepares the current stronger owner-wheel NVDA consumer. It performs local reads and writes fresh preparation outputs. It performs no network access, Git writes, workflow activation, application execution, build, model run, or product test execution.

The current reviewed consumer donor is public 92f750705f0190521e3182e9aa73e8c128400f3c. Its helper SHA256 is c91f4d1503c66dc3f80dec128a2a758e6a9be19c24a88b6e4e2199d613779ec1; its 55,073-byte workflow SHA256 is d67a5102644193b2101153ccc11d29e063657ea64b70f4f3408f8a08ddba9ac0. The workflow hash is an explicit input. No historical native gate count or workflow step count is embedded in the renderer.

## What is frozen before owner completion

Supply a clean checkout of the actual reviewed owner-control commit O and the original independent source collection for S. The freezer proves O has S as its sole parent and changes exactly the three owner controls, while S is a direct sole child of fd94 and preserves all three fd94 controls.

Expected module blobs, primary node identities, counts and subset hashes are derived from the original COLLECT_ONLY inventory. The original source inventory and log bytes are hashed and checked. Both the current canonical collector profile and the CI collector profile are supported explicitly, including their different original node digest encodings. Case IDs are preserved. The consumer's existing canonical digest function is used for its expected focused/subset fingerprints.

The retained focused map stays the original 69 modules. The five Linux native-deferred cases remain in the full expected inventory. Only the six already defined POSIX exceptions in the unchanged consumer are accepted for final Windows owner receipts.

Production counts come from immutable Git entries. Wheel/runtime counts come from the existing pinned, pure source-wheel inventory recipe, without building or importing the application. Paired source/installed owner gate blocks and complete ordered command selectors are bound using the unchanged consumer's own parsers.

When S contains the exact external .github/scripts/test_windows_nvda_audio_sessions.py, a separate original external collection is required. Its precise root namespace, rootdir, blank pythonpath, helper/test blobs, node IDs and original logs are retained separately. It never enters focused69 or the ordinary carr-library contract grammar. Collection does not grant external or native execution acceptance.

The freeze has no run, attempt, workflow or job IDs. Its source identity names O; its original collection provenance names S. Retain the resulting file and its SHA256 before the owner job completes.

## Usage

Use Python 3.11 with the project's existing packaging dependency. Inputs use the consumer's existing ordinary-file and single-link held-read guard.

    python -I -B prepare_consumer_binding.py check-template \
      --template-root /absolute/reviewed/consumer/control \
      --workflow-sha256 REVIEWED_WORKFLOW_SHA256

    python -I -B prepare_consumer_binding.py freeze \
      --template-root /absolute/reviewed/consumer/control \
      --workflow-sha256 REVIEWED_WORKFLOW_SHA256 \
      --owner-checkout /absolute/clean/reviewed/O/checkout \
      --owner ACTUAL_OWNER_40_HEX \
      --source-inventory /absolute/final-product-inventory/source-inventory.json \
      --external-inventory /absolute/final-external-inventory/source-inventory.json \
      --output /absolute/new/frozen-source-expectations.json

The source inventory's original sidecars must stay adjacent. The canonical profile uses collection-original.log. The CI profiles also use their original arguments.json and pytest-collection.json. Use the actual final S after all reviewed finite inputs are received; earlier 5a72 or 3fce preparation checks retain their own identities.

## Later rendering from genuine successful metadata

The renderer accepts the retained freeze hash, the existing helper's successful producer-admission record, and all three original API documents: owner-producer-run.json, owner-producer-attempt-jobs.json and owner-producer-artifacts.json. It reuses the unchanged run/job/artifact admission validators, including the exact successful paired steps. It rejects a freeze timestamp after owner completion.

    python -I -B prepare_consumer_binding.py render \
      --template-root /absolute/current/reviewed/consumer/control \
      --workflow-sha256 REVIEWED_WORKFLOW_SHA256 \
      --frozen /absolute/retained/frozen-source-expectations.json \
      --frozen-sha256 RETAINED_FREEZE_SHA256 \
      --admission /absolute/genuine/producer-admission.json \
      --api-directory /absolute/genuine/original-api-documents \
      --output /absolute/fresh/two-control-output \
      --report /absolute/fresh/render-review.json

Only PROFILE, SOURCE_EXPECTATIONS and the seven corresponding workflow environment bindings change. The full text inverse and every nonbinding helper AST remain identical to the explicitly selected templates. The helper is fixed; a separately reviewed workflow-only composition can be selected later without changing the source expectations or their original freeze time. Both workflow identities are recorded.

The renderer does not download the owner artifact. The unchanged consumer still must admit the original wheel, source, B/I, setup, CMD and source/installed cohort receipts, and complete native execution. The intended consumer commit has O as its sole parent and exactly the two generated control paths. This utility creates no commit or ref.

## Preparation evidence

The template checks inspect actual reviewed files. The collection preparation checks read original receipts only. verify_preparation.py exercises bounded data rendering and rejection paths using clearly synthetic temporary metadata; generated control bytes remain in memory and temporary inputs are deleted. Those checks do not represent successful admission of an actual producer.

No actual final owner freeze, producer binding or activation has been performed by this preparation. The end-to-end freeze is to run against the actual reviewed O when it exists.
