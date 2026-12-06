# Existing C12 native and Linux archive admission

The executable control and its two complete original-log expectations are frozen in commit 45000d5f3d7e8e658467a2527b368e51948d902f, sole parent c12c71fd09681c7bbd650a7ba74a44b254a734e5. This documentation records the receiving handoff; it changes no executable control, original identity or product byte.

## Original inputs and scope

- Native artifact 15978848244: 28260 bytes, SHA256 188327c19f94d8c864766965b709bc96dab39025f4c49a8850bf53815dfbd81a.
- Linux artifact 15979553362: 189809 bytes, SHA256 acd272d931fc57fab79a22dbc4495b235adc1b35d060d539fb9fc4b9fb949f42.
- Both originals belong to run 47629973220, attempt 1, source C12. Original component jobs are 146020024148 and 146020024163. A later integrated rerun does not replace these executions.
- Native expectations describe 10 whole modules and 346 unique parent PASS outcomes. Linux expectations describe 245 whole modules and 8189 unique parent PASS outcomes, plus 176 separately counted successful subtests.
- Only five actually retained Linux JUnit files receive the unchanged source JUnit reader. No missing ordinary XML, physical/manual accessibility, independent language quality or whole-CARR-run acceptance is inferred.

The receiving workflow uses one additional raw transport of each same original ZIP, checks whole archive bytes and every member CRC and identity, retains the originals and resulting receipts, then emits CARR_SAME_ORIGINAL_ADMISSION_V1. Previous local materialization remains zero. Raw transport and product execution are separate events; this workflow performs no product build or test.

## Shared reader

The pinned admit_archives.py is 35095 bytes, Git blob e8a59726df54973ad6be292f0b03843b123a5285, SHA256 cafab27cd1822879c74f0e528c97d3bbbd79d61f66c4b432b2d3763760fd899b.

Load it with runpy.run_path(pinned_program, run_name="archive_reader"), then call admit_zip(raw_path, expected_size, expected_sha256, {"members": limit, "member_bytes": limit, "total_bytes": limit}, wanted_members=()). The return is (container_manifest, selected_member_bytes). The primitive performs no writes or extraction and sets product_outcome to NOT_INFERRED. Other component owners retain their own original identities, explicit finite limits and outcome criteria.

## Activation record

The documentation ref and operational ref were each created once at 45000d5f and read back exactly. Bounded primary reads through 11:52 UTC showed no workflow run for the operational branch or commit. No runner execution or archive acquisition had occurred.

This README provides the durable receiving handoff and a single ordinary fast-forward change on the existing operational ref, with expected old head 45000d5f and force=false. The five reviewed executable/binding/expectation blobs and source/product trees are unchanged. The absence of the initial run is an observation; no unverified cause is assigned to GitHub permissions, tokens or runner availability. An actual run and retained admission result must be observed before admission is marked DONE.

Primary coordination: https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7456903080
