# RES-15 A01 — live receiver reconciliation

Observed: 2026-12-14T15:29Z. Control source: `resonance/release-control-v1`. This is a scoped integration checkpoint, not release acceptance and not a CEU promotion.

## Exact live identities

- Canonical `carr-library`: HEAD `34f3299ec880fcd076fa4d595ccf82587cf466c2`, tree `1f40cc3fa8f0d5655da12950afea0653005c8d87`.
- Product PR #2204: base `34f3299ec880fcd076fa4d595ccf82587cf466c2`; current HEAD `45d5af1d9804bacbc4a3dead9b5384a6faf4c8aa`, tree `85e029a39a6aaf243b7254ad43ca56f67957cbbf`; OPEN, non-draft, mergeable, not merged.
- Previous receiver checkpoint: `9161bd33eb3e496c9def64c8a0f587ca9fcc41c2`, tree `16292b340bd6c080ac85c962676d064ac4141a1c`. Current receiver is 11 commits ahead / 0 behind it; the exact four changed paths are:
  - `.github/workflows/res05-receiver-music-source.yml`
  - `.github/workflows/res07-source-qualification.yml`
  - `carr-library/src/carr_library/audio/music_binary.py`
  - `carr-library/tests/audio/test_res05_music_binary_guard.py`
- The current candidate is 1,118 commits ahead / 0 behind both canonical HEAD and application commit `4cdafe53399e729d97bdea0b997cd19ea09ff6e2`. Full recursive tree comparison application→current receiver: 8,150 vs 8,689 blob entries; 7,132 identical, 464 added, 449 modified, 0 deleted (913 changed blobs). Historical C12 merge `2dce22bb4428ac0a837503a45967532296d5cd2c` is an ancestor (2,119 ahead / 0 behind); this preserves the accepted historical delivery but does not qualify the current receiver.

## Donor reconciliation

### #3045 — RES-14 maintenance/privacy

The donor is merged to canonical at `34f3299`. Three-tree comparison used base tree `72bb83a7a6d10404a10768bfda4fddb980b63fe0`, donor/canonical tree `1f40cc3fa8f0d5655da12950afea0653005c8d87`, and live receiver tree `85e029a39a6aaf243b7254ad43ca56f67957cbbf`. All five donor postimages are byte-identical on the live receiver:

| Path | Base blob | Donor = receiver blob |
|---|---|---|
| `carr-library/packaging/windows_installer/maintenance.py` | `1080173e58f110f9bb2fd6746454341a79a4fc9f` | `b46b02a092c56e89385977b6e312bbcb9d5460b8` |
| `carr-library/packaging/windows_installer/managed_update.py` | `1475d072c4cd80015929925652646489de6540ff` | `d28816c3078c88388d6861456b075ec4c7ad53ac` |
| `carr-library/tests/packaging/test_managed_maintenance_host.py` | `26784e552ef0bae714e155557c49b91410d7ba2a` | `c3cca87b0d10f8a1ad00069e530985585fd1bcd6` |
| `carr-library/tests/packaging/test_res14_standalone_cli_privacy.py` | absent | `9e20428fd5d3bda3c3622837dd1267f3a389277a` |
| `carr-library/tests/packaging/test_standard_installer.py` | `6128bf77fd245b69a0bf8e5d54f0c55b074dbab7` | `bd761b83d0e9eb4edec9b6e59cef35664484330d` |

Decision: no transplant or cherry-pick; all 5/5 are already present exactly.

### #3006 — RES-08 player/converter

Three-tree comparison: base `72bb83a7a6d10404a10768bfda4fddb980b63fe0`, donor `5d634ec6e6528274e1d1c1154fb5972d15063fca`, current receiver `85e029a39a6aaf243b7254ad43ca56f67957cbbf`. All 18 paths are present: 10 exact donor postimages, 8 evolved receiver postimages, 0 absent.

Exact donor paths (10):
- `carr-library/scripts/windows_playback_controls_smoke.py`
- `carr-library/tests/audio/test_res03_master_playback_preflight.py`
- `carr-library/tests/audio/test_res08_aiff_comm_extent.py`
- `carr-library/tests/audio/test_res08_aiff_sound_extent.py`
- `carr-library/tests/audio/test_res08_duration_disclosure.py`
- `carr-library/tests/audio/test_res08_long_conversion.py`
- `carr-library/tests/audio/test_res08_rf64_unknown_outer.py`
- `carr-library/tests/audio/test_res08_rf64_virtual_extent.py`
- `carr-library/tests/audio/test_res08_riff_unknown_outer.py`
- `carr-library/tests/ui/test_res08_overlay_intent.py`

Evolved receiver paths (8):
- `.github/workflows/res08-source-qualification.yml`
- `carr-library/src/carr_library/audio/media_worker.py`
- `carr-library/src/carr_library/ui/audio_studio.py`
- `carr-library/src/carr_library/ui/studio_labels.py`
- `carr-library/tests/audio/test_media_conversion.py`
- `carr-library/tests/audio/test_res08_asf_extent.py`
- `carr-library/tests/audio/test_res08_declared_extent.py`
- `carr-library/tests/audio/test_res08_mp3_extent.py`

Function-level review:
- `media_worker.py`: 11 donor-sensitive functions have evolved in the receiver: `stream_hash`, `_check_riff_wave_data_extent`, `check_declared_extent`, `_mp3_frame_size`, `_mp3_id3v1_boundary`, `_mp3_check_frame_count`, `check_mp3_extent`, `check_adts_extent`, `check_asf_extent`, `_check_rf64_wave_data_extent`, `_check_aiff_sound_extent`.
- `audio_studio.py`: 47 existing donor function bodies evolved; receiver also contains 22 receiver-only methods, including dialogue-suggestion, span-voice edit, admission/delivery guard and revision/retirement paths. `AudioStudioDialog._play_after_progress` is an exact donor postimage. Do not replace the file wholesale.
- All donor test functions are retained; the 8 evolved test/workflow files are not absent, and their current receiver versions must remain authoritative.

Decision: keep receiver versions. No cherry-pick, no wholesale merge of #3006. A future additive patch is justified only by a demonstrated missing behavior or failing current receiver test, not by the existence of this donor.

## cloud-handoff relation

Live `resonance/cloud-handoff` HEAD remains `b628da741b6ba0f198e7acfbf5b04898f53b0add`. It diverges from canonical (2,094 ahead / 445 behind) and from the current receiver (2,094 ahead / 2,557 behind). Do not merge or transplant this branch wholesale. Any useful component requires exact path, contract, and three-tree comparison against current receiver and canonical.

## First actual acceptance barrier

- Run [49307245062](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49307245062) is CANCELLED on old receiver `9161bd3`; it is not a FAIL and supplies no current acceptance.
- Product run [49321064000](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49321064000) is PENDING on first parent `277857a37a1cc71432657ab78d9c69a6a3edc6c3`, with 0 jobs. It is not the live merge-head `45d5af1`.
- Current-head parent admission [49321095437](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49321095437) is QUEUED on exact `45d5af1`; one source-admission job `151764291356` is queued. It explicitly does not build/install; final build/install remains NOT_RUN.
- Therefore there is no current-head full Source+Installed PASS and no basis to accept or promote the candidate. After exact parent admission terminates, run the full Source+Installed matrix on `45d5af1` (or its exact, reviewed successor), not on `277857a` or `9161bd3`. Inspect every Windows/Linux job, first causal failure, JUnit and artifacts.

## Control accounting and result

The live release/control state currently reports 33/54 CEU DONE (four directions 3/3: D11, D13, D14, D15), while the supplied run prompt says 34/54. The discrepancy is unresolved; this checkpoint promotes no CEU. RELEASE candidate `ab1f6ea1874a17607c65e241ffc0e7f7f510cce9`, Plan 7 and both end-to-end routes remain historical accepted control points, not acceptance of current receiver `45d5af1`.

**A01 result:** exact ancestry, donor overlap and first acceptance barrier established. Receiver retained; #3006/#3045 not re-transplanted; cloud-handoff not merged. Candidate remains OPEN / NOT ACCEPTED. Next action is exact current-head admission result, then full current-head Source+Installed qualification.


## Current-head workflow census (observed after checkpoint creation)

For exact receiver HEAD `45d5af1d9804bacbc4a3dead9b5384a6faf4c8aa`, `fetch_commit_workflow_runs(event=pull_request)` returned 23 workflow runs: 12 QUEUED, 3 PENDING, 8 COMPLETED/SKIPPED, and 0 completed failures. The skipped workflows are not counted as failures or passes. The `push` event query returned no runs for this exact merge-head SHA.

The 23-run census is supplemental to the exact run identities above. In particular, source-only parent admission 49321095437 is still QUEUED; the full product run 49321064000 is still PENDING with zero jobs on `277857a`, not `45d5af1`. Thus the census does not change the acceptance decision: current-head full Source+Installed qualification remains NOT_RUN.
