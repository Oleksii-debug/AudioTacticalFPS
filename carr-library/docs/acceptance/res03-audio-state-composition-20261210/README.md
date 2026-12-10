# Current audio-state recovery composition

**DONE_SOURCE for the three exact Linux composition cases below.** This does not
complete Plan 2, Plan 3, Windows/native qualification or musical/voice quality.

The tested application is `0f8f3e72bad852411a9adeb2e49f4655f7fe8a8a`
([PR #3857](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3857)), source
tree `bfbff8817662b774d055c12556265dd9bfaa1f8f`. It contains the scene-description
candidate, received selected-span languages, role stem layout and saved resource
policies. Product code was not changed by this experiment. No PASS is carried
automatically to a later source tree.

The ordinary full-library file/SQLite routes follow the separate accepted
[PR #3870 fixture](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3870).
That fixture covers selected voices and resource policies; this experiment adds
the distinct current composition. Literal selected spans and structured music
remain **two separate projects**, matching their existing APIs.

## Actual result

Python 3.12.16 on Linux: **3 cases PASS, 0 FAIL**, 6.124301 seconds. Each case
reopens its resulting library in an independent Python process loaded from the
exact candidate source. The final producer and stdout are retained without
alteration, with SHA-256 and byte lengths in `manifest.json`.

| Case | What was actually exercised |
| --- | --- |
| Full backup, delete and restore | Save both projects and distinct recovery drafts; create the ordinary full-library backup; delete only this probe's generated source library; restore into another Unicode path; reopen both saved and recovery states in a new process. |
| First narration, second music, first policy | Create two diverged backups from the same seed; preview and explicitly resolve both project conflicts and the policy conflict through the existing backup merge; independently reopen the chosen combination. |
| Second narration, first music, second policy | Repeat with all three choices reversed and independently reopen that different combination. |

Each resulting library retains:

- Studio version 5 literal narration and version 2 selected-span records, with
  `uk-UA` in the saved project and `sk-SK` in its distinct recovery draft.
- A separate structured project using production schema 4, with different
  saved/recovery music descriptions and role layouts `mono/stereo` versus
  `stereo/mono`.
- Exact immutable source text, typed edit history, saved and recovery JSON
  bytes, and generated library-original files.
- Saved thermal and whole-production time policies and relocated managed output
  paths. The GPU identity and voice/profile IDs are inert synthetic fixtures.
- Unchanged input backups. Merge receipts confirm no execution was resumed and
  no credentials were copied.

## Retained probe correction

The first attempt and its diagnostic repeat both failed in the **probe** after
the restored production plan already matched. `NarrationEdit.substitutions` is
a tuple in the typed draft and a list after JSON transport to the fresh process.
The diagnostic log shows identical JSON representations. The final comparison
replays the expected JSON through the existing strict
`NarrationDraft.from_dict` contract before comparing the typed dictionaries.
Both prior logs are retained. No production source, persisted value or
acceptance condition was relaxed or changed.

## Reproduction and limits

Use the declared core/test environment with `PYTHONPATH` pointing to the exact
candidate's `carr-library/src` and `carr-library` directories. Run the retained
`probe.py` from a separate evidence location; it requires the imported checkout
to be exactly the tested commit and to have unchanged tracked files. Temporary
libraries are created below the probe's directory and only those owned
synthetic libraries are removed.

This verifies file/SQLite composition and durable typed state. It does not
download or invoke models, configure GPU hardware, synthesize music or voices,
exercise a Windows UI, use physical audio devices, establish output rights or
replace independent listening. Required existing source/native gates on
PR #3857 remain separate.
