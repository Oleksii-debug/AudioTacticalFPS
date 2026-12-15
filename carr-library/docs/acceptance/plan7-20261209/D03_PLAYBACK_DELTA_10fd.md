# D03 manual-episode source carry: receiver 10fdc98 playback-path correction

## Decision and boundary

The single new production change from `515fd710c3e14c4b0cad01f972ce706956ed3ea6` to receiver `10fdc98dc7242b8e5cd7027c5869db10e0a239ac` preserves the previously accepted D03 manual full-episode source scope. The receiver tree is `602814ef8bce9a758d0ffb80e4a6aeab505e71ce`. This is a read-only source carry, with no new model, source-suite or native execution.

The retained original Windows/Linux manual acceptance and newer Linux shared-render bridge remain as recorded in `D03_D15C_CARRY_REVIEW.md`: original source `af0e103ed93f131aa3986f57c5efcac6f68b9872`, run `48269487879`, and actual shared-render source `b240369e96c53d7437d2f0bb5fe87f21dcbf3ad1`, run `48311528501`. Their original evidence and platform boundaries remain unchanged.

## Exact source comparison

The public receiver commit and recursive file tree were read directly. The following complete files remain byte-identical to the actual b240 shared-render source:

| File | Exact Git blob |
| --- | --- |
| `carr-library/scripts/qualify_res03_full_episode.py` | `6ad15513fddf7e9583f45d50643e474d871c10b3` |
| `carr-library/src/carr_library/audio/production.py` | `7b8f12be3ed49c539052a77381d7f2772fbfcf35` |
| `carr-library/src/carr_library/audio/publishing.py` | `1d60af5e4356ea07b5fa776b935362ea5a528d21` |
| `carr-library/src/carr_library/ui/audio_studio.py` | `5e89efafa77d64100db19b446ab05b7e8f0db022` |

The changed `audio/playback_processing.py` blob is `e062773610060ca7e2e5a12d7c998ae329599d3c`; it is not equal to b240's `6eeb0fcd37a6f70ce43029f58132d0e36d9768cc`. Accordingly, the earlier statement that the whole audio subtree was byte-identical at e437 is not extended to this receiver.

## What the change does

The patch moves the newly owned playback stage and output-path derivation into the existing cleanup-protected `try`, and resolves `TemporaryDirectory.name` through the existing `checked_directory`. The derived `playback.wav` path therefore uses the same canonical directory identity as the player on Windows when TEMP supplies an 8.3 alias. A directory-admission exception reaches the existing `except BaseException` and releases the temporary directory before any processor invocation. The following source/root guards, resource reservation, FFmpeg command, content verification, prepared-result ownership and explicit playback approval are unchanged.

The accepted episode qualifier calls `StudioController.render` for cancellation, resume, editing, alternate takes, replay and restore. That controller delegates to the unchanged `audio.production.render_project`. Its `review_line_playback` check calls the unchanged publishing service to resolve a verified master-WAV interval; that service returns a path and time range under the project lock. These paths do not call playback-control preparation. The changed function belongs to the separate ordinary playback-controls action in the Studio window.

Consequently, this delta does not alter the executed manual render/reuse/restore route. Current player acceptance remains attached to its separate RES-02 evidence. This addendum is limited to this one production delta and does not replace the independently qualified current provider, preference or full-library merge receipts.

## Primary source references

- [Receiver commit and exact patch](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/10fdc98dc7242b8e5cd7027c5869db10e0a239ac)
- [Actual retained shared-render source](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/b240369e96c53d7437d2f0bb5fe87f21dcbf3ad1)
- Independent machine-readable comparison: `playback10-source.json`, recording public commit/tree/parent, five exact current blobs, exact b240 blobs and the narrow patch.
