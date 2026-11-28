# Inspect completed audio for silence

Audio Studio can inspect the current completed PCM master without changing the audio, saved narration or completion receipt. The report identifies spans that satisfy your amplitude and duration criteria. It does not decide whether a pause is intentional or whether spoken content is correct.

## Review a completed project

Open **Audio → Open Audio Studio**, choose **Saved library projects**, and select the project. On **Production**, enter **Silence inspection threshold in dBFS** and **Minimum silence duration in seconds**, then activate **Inspect completed audio for silence**.

The default values are −60 dBFS and two seconds. The threshold must be a finite number from −120 through 0 dBFS; duration must be positive and at most 86,400 seconds. Invalid values are refused before worker admission.

The report appears in the existing read-only **Audio Studio status and render progress** control. You can select and copy it. Inspection uses the same current Studio worker and the existing per-library resource broker. It does not start or replace playback.

## Meaning of an interval

Every PCM16 channel must be at or below the chosen amplitude threshold. A stereo frame with one louder channel is outside the quiet interval. The duration criterion is converted to the minimum whole number of sample frames that satisfies it.

Ranges are half-open: a report of `Frames [800, 4800)` includes frame 800 and ends immediately before frame 4800. The report also shows seconds, total matching intervals, how many are retained, and how many were omitted from the bounded display. At most 1,000 intervals are retained, while the complete master is scanned and all qualifying frames are counted.

The report binds the master, exact measured timeline, source-script digest and project fingerprint. Source digests are provenance; inspection does not reopen external originals or regenerate missing audio.

## Cancellation and current-file validation

**Cancel studio operation** cancels the actual pending or active inspection through its existing owner. Closing Studio while its worker is pending retains that owner until work settles.

The service validates the completed artifact graph and selected byte/time allowance before scanning. It hashes the complete PCM file, including trailing RIFF data, and rechecks the receipt-bearing metadata. Final validation retains the master, timeline, completion receipt and typed plan descriptors together through fresh complete byte checks and the final cancellation callback. The final file/parent/native-identity sweep and release invoke no caller callback. This keeps cancellation responsive for large masters and prevents a late callback from changing an earlier-verified Windows input through a same-size rewrite.

No result is granted for a changed source graph, changed current project, bad receipt, missing file, unsupported PCM input, cancellation or exceeded allowance. A report is read-only; editing audio remains a separate explicit action.

## Evidence and limits

The current-owner test design covers real mono/stereo samples, threshold and duration boundaries, complete-file hashes, bounded interval retention, cancellation during actual reads, real saved renders and resource admission, same-size mutations, current-project changes, and actual worker completion after a presentation owner withdraws.

The native probe drives the real Audio menu, saved-project chooser, notebook and named fields. It uses an authored constant-PCM fixture through the actual current FFmpeg production path, then performs real inspections and cancellation. The fixture signal and voice enumeration are disclosed; they do not qualify speech quality or physical audio.

At this source checkpoint, current component execution is pending. Previous native Studio evidence belongs to the historical component. A specific external editor, physical listening, native file picker and NVDA remain outside this probe's claims.
