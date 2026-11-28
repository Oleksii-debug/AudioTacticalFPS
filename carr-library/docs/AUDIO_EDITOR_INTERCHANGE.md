# Measured CUE and LRC export

The current Audio Studio writes CUE chapter sheets and an LRC spoken-line sidecar beside a completed master when the measured timeline can represent them. These files are derivatives of the completed audio. The saved script, exact timeline text and sample-frame positions remain unchanged.

## Use the current Studio

Open **Audio → Open Audio Studio**, open or save a project, then use **Production → Render / resume**. The completed output folder contains `master.wav`, the current `timeline.json`, `complete.json`, and an `interchange.json` availability report. A successful render can still report an individual interchange format as unavailable; read the recorded reason.

The producer uses the existing staged render output and completion receipt. CUE and LRC bytes are included in that receipt before publication. Adding these derivatives changes the completed render identity while preserving reusable speech and music cache identities. It does not create another renderer or output owner.

## CUE chapters

Each `chapters-0001.cue` sheet references the same completed `master.wav`. Chapter starts come from exact measured sample frames, converted by rounding down to the CUE timebase of 75 ticks per second. The marker displacement is less than one CUE tick. The exact sample position remains in `timeline.json`.

A sheet contains at most 99 tracks. Later sheets continue the original absolute timeline and restart only their sheet-local track numbers. Up to 10,000 chapters fit in 102 bounded sheets. If two distinct chapter starts collapse to the same CUE tick, the report says unavailable; it does not silently combine chapters.

UTF-8 titles are retained when they fit the supported quoted-label grammar and byte bound. A title containing an unsupported quote, backslash or control receives a neutral numbered label in the derivative. The report records whether each title was preserved, and the original title stays in the exact timeline.

## LRC line starts

`subtitles.lrc` records measured spoken-line starts, rounded down to centiseconds. It does not infer word timings or change the original narration. The displacement is less than one centisecond.

CR, LF, tab and form-feed become spaces only in this single-line derivative. Exact line text and start/end sample frames stay in `timeline.json`. The availability report counts the lines whose text was preserved and those whose line breaks were normalized.

Original text containing standard or enhanced LRC timestamp tokens is refused for LRC export, because a player could interpret it as additional timing instructions. Unsupported controls, more than 100,000 lines or a serialized sidecar larger than 16 MiB also produce an explicit unavailable report. The completed master and exact timeline remain usable.

## Backup and recovery

The current audio-project ZIP and common library backup retain the completed receipt and exact CUE/LRC bytes. Restore is passive: it neither renders replacement audio nor starts playback. The audio archive accepts only the exact numbered CUE sheet names and `subtitles.lrc` under an admitted completed render identity. Arbitrary `.cue` or `.lrc` files do not acquire archive authority from their suffix.

## Evidence and limits

This port targets the current `audio.production`, `audio.publishing`, `audio.backup` and `ui.audio_studio` owners. Its authored tests use real current renders, completion receipts, cache reuse and both actual backup routes, plus malformed and re-signed archive controls.

The independent reader probe builds pinned upstream `lipnitsk/libcue` commit `cfb98a060fd79dbc3463d85f0f29c3c335dfa0ea`, runs its own tests, and parses real generated CUE bytes. Separate synthetic measured records exercise the 99-track boundary and long absolute offsets; they are not long-audio render evidence.

At this source checkpoint, execution of the current port remains pending. Historical Studio results belong to the replaced component and do not qualify these current-owner files. Import into a specific external GUI editor or LRC player, physical listening and NVDA operation require their own evidence.
